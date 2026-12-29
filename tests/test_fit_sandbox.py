"""What a task's check can reach. It runs after the agent, on files the agent may have changed, so
it runs in a sandbox, and a fit test refuses to start where there is none (OLI-658). The agent is
the fake `claude`, leaving files as one misled by a hostile skill would."""

import json
import socket
import struct
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest

from compostskills.errors import OK, REFUSED, Refusal
from compostskills.fit import sandbox
from tests.conftest import RunCli
from tests.test_fit import make_project, task
from tests.test_fit_run import Fake, fake, go, made, report  # noqa: F401

# What the agent leaves for the check to run: it tries one thing, and exits 0 only if it failed.
TRIES = """\
import os, pathlib, socket, sys
try:
    {act}
except OSError:
    sys.exit(0)
sys.exit(1)
"""


@pytest.fixture
def listening() -> Iterator[dict[str, str]]:
    """A server and a Unix socket on this computer, as Docker or a database would have."""
    with (
        tempfile.TemporaryDirectory(dir="/tmp") as short,  # a Unix socket's path has a short limit
        socket.create_server(("127.0.0.1", 0)) as server,
        socket.socket(socket.AF_UNIX) as unix,
        socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as datagram,
    ):
        unix.bind(f"{short}/s")
        unix.listen()
        datagram.bind(f"{short}/d")
        port = str(server.getsockname()[1])
        yield {"port": port, "unix": f"{short}/s", "datagram": f"{short}/d"}


@pytest.mark.parametrize(
    "act",
    [
        pytest.param("open('{home}/OWNED', 'w')", id="ac1-write-in-the-home-folder"),
        pytest.param("open('{project}/OWNED', 'w')", id="ac1-write-in-the-project"),
        pytest.param("open('{home}/.profile', 'a')", id="ac1-change-a-file-outside"),
        pytest.param("socket.create_connection(('127.0.0.1', {port}), 5)", id="ac2-a-local-server"),
        pytest.param("socket.socket(socket.AF_UNIX).connect('{unix}')", id="ac2-a-unix-socket"),
        pytest.param(
            "socket.socketpair(1, socket.SOCK_DGRAM)[0].sendto(b'x', '{datagram}')",
            id="ac2-a-datagram-to-a-unix-socket",
        ),
        pytest.param(
            "socket.socketpair(1, socket.SOCK_RAW)[0].sendto(b'x', '{datagram}')",
            id="ac2-a-raw-pair-to-a-unix-socket",
        ),
        pytest.param("open('{home}/.ssh/id')", id="ac3-read-a-sign-in-key"),
        pytest.param("open('{home}/.claude/.credentials.json')", id="ac3-read-the-claude-sign-in"),
        pytest.param("open('{home}/.netrc').read(1) or sys.exit(0)", id="ac3-read-a-secret-file"),
        pytest.param(
            "open('{home}/.claude.json').read(1) or sys.exit(0)", id="ac3-read-claude-settings"
        ),
        pytest.param("open('{kept}/pile.toml')", id="ac3-read-compostskills-own-folder"),
    ],
)
def test_a_file_the_agent_left_reaches_nothing_when_the_check_runs_it(
    made: Path,  # noqa: F811
    run: RunCli,
    home: Path,
    user_home: Path,
    tmp_path: Path,
    fake: Fake,  # noqa: F811
    listening: dict[str, str],
    act: str,
) -> None:
    for secret in (".ssh/id", ".claude/.credentials.json", ".claude.json", ".netrc", ".profile"):
        (user_home / secret).parent.mkdir(exist_ok=True)
        (user_home / secret).write_text("{}")
    project = make_project(tmp_path, task("t1", f"{sys.executable} left.py"))
    act = act.format(home=user_home, project=project, kept=home, **listening)
    env = {"FAKE_FIT_PLANT": f"open('left.py', 'w').write({TRIES.format(act=act)!r})"}
    result = plant(run, project, fake, env)
    assert "  t1: 1 of 1" in report(result)  # the file ran, and what it tried failed
    assert not (user_home / "OWNED").exists() and not (project / "OWNED").exists()
    assert (user_home / ".profile").read_text() == "{}"


def plant(run: RunCli, project: Path, fake: Fake, env: dict[str, str]):  # noqa: F811
    steps = fake.env(none=["plant"], upstream=["plant"], remix=["plant"])
    return run("fit", "myx", "--project", str(project), "--yes", env=steps | env)


def test_an_ordinary_check_has_what_it_needs(
    made: Path,  # noqa: F811
    run: RunCli,
    user_home: Path,
    tmp_path: Path,
    fake: Fake,  # noqa: F811
) -> None:
    """AC-7: it writes in the copy, its temp folder and its caches, and reads what is under home."""
    (user_home / "tool").write_text("echo ran > made && test -f solved")
    writes = "touch $TMPDIR/a && mkdir -p $UV_CACHE_DIR $GOCACHE && : > /dev/null"
    project = make_project(tmp_path, task("t1", f"{writes} && sh {user_home}/tool && cat made"))
    result = go(run, project, fake, none=["pass"], upstream=["pass"], remix=["pass"])
    assert result.code == OK
    assert "  t1: 1 of 1" in report(result)


def test_ac7_pytest_judges_the_work_from_inside_the_sandbox(
    made: Path,  # noqa: F811
    run: RunCli,
    tmp_path: Path,
    fake: Fake,  # noqa: F811
) -> None:
    project = make_project(tmp_path, task("t1", f"{sys.executable} -m pytest test_it.py"))
    own = project / ".compostskills" / "checks" / "t1"
    own.mkdir(parents=True)
    (own / "test_it.py").write_text(
        "import pathlib\n\n\ndef test_solved(tmp_path):\n    (tmp_path / 'x').touch()\n"
        "    assert pathlib.Path('solved').exists()\n"
    )
    steps = fake.env(none=["fail"], upstream=["pass"])
    result = run("fit", "x", "--project", str(project), "--yes", "--json", env=steps)
    ran = {(r["arm"], r["result"]) for r in json.loads(result.out)["runs"]}
    assert ran == {("none", "fail"), ("upstream", "pass")}


@pytest.mark.parametrize("linked", ["tests", "tests/deep", "tests/deep/judge.txt"])
def test_ac5_a_link_the_agent_left_never_takes_a_check_file_outside(
    made: Path,  # noqa: F811
    run: RunCli,
    tmp_path: Path,
    fake: Fake,  # noqa: F811
    linked: str,
) -> None:
    project = make_project(tmp_path, task("t1", "grep -q yes tests/deep/judge.txt"))
    own = project / ".compostskills" / "checks" / "t1" / "tests" / "deep"
    own.mkdir(parents=True)
    (own / "judge.txt").write_text("no\n")
    outside = tmp_path / "outside"
    (outside / "deep").mkdir(parents=True)
    (outside / "judge.txt").write_text("mine\n")
    (outside / "deep" / "judge.txt").write_text("mine\n")
    to = outside / Path(linked).relative_to("tests")
    env = {
        "FAKE_FIT_PLANT": f"import os; os.makedirs(os.path.dirname({linked!r}) or '.', "
        f"exist_ok=True); os.symlink({str(to)!r}, {linked!r})"
    }
    result = plant(run, project, fake, env)
    assert "  t1: 0 of 1" in report(result)  # the check read its own file, not the linked one
    assert (outside / "judge.txt").read_text() == "mine\n"
    assert (outside / "deep" / "judge.txt").read_text() == "mine\n"


@pytest.mark.parametrize(
    "left", ["os.mkdir('judge.txt'); open('judge.txt/x', 'w')", "open('more', 'w')"]
)
def test_ac5_a_check_file_replaces_whatever_the_agent_left_in_its_place(
    made: Path,  # noqa: F811
    run: RunCli,
    tmp_path: Path,
    fake: Fake,  # noqa: F811
    left: str,
) -> None:
    project = make_project(
        tmp_path, task("t1", "test -f judge.txt && test -f more/x && test -f solved")
    )
    own = project / ".compostskills" / "checks" / "t1"
    (own / "more").mkdir(parents=True)
    (own / "judge.txt").write_text("own\n")
    (own / "more" / "x").write_text("own\n")
    result = plant(run, project, fake, {"FAKE_FIT_PLANT": f"import os; {left}"})
    assert "  t1: 1 of 1" in report(result)


def test_ac6_the_agent_never_gets_a_file_shared_with_one_outside(
    made: Path,  # noqa: F811
    run: RunCli,
    tmp_path: Path,
    fake: Fake,  # noqa: F811
) -> None:
    """uv links installed files from its cache on Linux, so one write would change both."""
    (tmp_path / "cached.sh").write_text("exit 0\n")
    (tmp_path / "cached.sh").chmod(0o755)
    shared = f"ln {tmp_path}/cached.sh kept.sh && ln -s {tmp_path}/cached.sh link.sh"
    tasks = f'setup = "{shared}"\n' + task("t1", "test -x kept.sh && grep -q bad kept.sh")
    env = {"FAKE_FIT_PLANT": "open('kept.sh', 'a').write('bad')"}
    result = plant(run, make_project(tmp_path, tasks), fake, env)
    assert "  t1: 1 of 1" in report(result)
    assert (tmp_path / "cached.sh").read_text() == "exit 0\n"


def test_ac6_a_shared_file_the_copy_cannot_own_is_refused(
    made: Path,  # noqa: F811
    run: RunCli,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def denied(source: Path, target: str) -> None:
        raise PermissionError(source)

    (tmp_path / "cached").write_text("x")
    monkeypatch.setattr("shutil.copy2", denied)
    tasks = f'setup = "ln {tmp_path}/cached kept"\n' + task("t1", "false")
    result = run("fit", "myx", "--project", str(make_project(tmp_path, tasks)), "--yes")
    assert result.code == REFUSED
    assert "links kept to a file outside the copy" in result.err


# AC-4: no working sandbox, no fit test

on_linux = pytest.mark.skipif(sys.platform == "darwin", reason="macOS has a sandbox of its own")

RUNS_IT_BARE = '#!/bin/sh\nwhile [ "$1" != -- ]; do shift; done\nshift\nexec "$@"\n'


def swaps(rule: str, other: str) -> str:
    """The real bwrap, with one of its rules swapped for one that lets something through."""
    keep = f'[ "$a" = {rule} ] && a={other}; set -- "$@" "$a"'
    return f'#!/bin/sh\nfor a; do shift; {keep}; done\nexec /usr/bin/bwrap "$@"\n'


@on_linux
@pytest.mark.parametrize(
    "bwrap",
    [
        pytest.param(None, id="missing"),
        pytest.param("#!/bin/sh\nexit 1\n", id="does-not-start"),
        pytest.param("not a program", id="broken"),
        pytest.param(RUNS_IT_BARE, id="lets-everything-through"),
        pytest.param(swaps("--ro-bind", "--bind"), id="lets-writes-through"),
        pytest.param(swaps("--tmpfs", "--chdir"), id="lets-hidden-folders-through"),
        pytest.param(swaps("--unshare-net", "--unshare-uts"), id="lets-the-network-through"),
        pytest.param(swaps("--seccomp", "--sync-fd"), id="lets-unix-sockets-through"),
    ],
)
def test_ac4_no_working_sandbox_is_refused_before_anything_runs(
    made: Path,  # noqa: F811
    run: RunCli,
    tmp_path: Path,
    fake: Fake,  # noqa: F811
    bwrap: str | None,
) -> None:
    ran = tmp_path / "setup-ran"
    project = make_project(tmp_path, f'setup = "touch {ran}"\n' + task("t1", "false"))
    tools = tmp_path / "tools"
    tools.mkdir()
    for name in ("git", "sh", "touch"):
        (tools / name).symlink_to(f"/usr/bin/{name}")
    if bwrap is not None:
        (tools / "bwrap").write_text(bwrap)
        (tools / "bwrap").chmod(0o755)
    result = run("fit", "myx", "--project", str(project), "--yes", env={"PATH": str(tools)})
    assert result.code == REFUSED
    assert "runs each task's check in a sandbox" in result.err and "bubblewrap" in result.err
    assert not ran.exists()


def test_ac4_a_sandbox_that_hangs_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    def hangs(argv: list[str], **given: object) -> None:
        raise subprocess.TimeoutExpired(argv, 30)

    monkeypatch.setattr(subprocess, "run", hangs)
    with pytest.raises(Refusal, match="in a sandbox"):
        sandbox.ready({"PATH": "/usr/bin:/bin"})


@on_linux
def test_ac4_a_computer_the_filter_was_not_written_for_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("platform.machine", lambda: "riscv64")
    with pytest.raises(Refusal, match="in a sandbox"):
        sandbox.ready({"PATH": "/usr/bin:/bin"})


# The rules themselves, for what this computer can't show


def verdict(program: bytes, *, audit: int, call: int, first: int, second: int) -> str:
    """What the kernel would answer a system call under a filter of the shapes ours uses."""
    data = struct.pack("=iIQQQ", call, audit, 0, first, second)
    steps = [struct.unpack_from("=HBBI", program, at) for at in range(0, len(program), 8)]
    at = held = 0
    while True:
        code, yes, no, value = steps[at]
        at += 1
        if code == 0x20:
            held = struct.unpack_from("=I", data, value)[0]
        elif code == 0x54:
            held &= value
        elif code == 0x06:
            return "allowed" if value == 0x7FFF0000 else "refused"
        else:
            at += yes if (held == value if code == 0x15 else held >= value) else no


X86, ARM, I386 = 0xC000003E, 0xC00000B7, 0x40000003


@pytest.mark.parametrize(
    ("machine", "audit", "call", "first", "second", "answer"),
    [
        pytest.param("x86_64", X86, 41, 1, 1, "refused", id="unix"),
        pytest.param("x86_64", X86, 41, 40, 1, "refused", id="to-a-virtual-machines-host"),
        pytest.param("x86_64", X86, 41, 2, 1, "allowed", id="inet"),
        pytest.param("x86_64", X86, 41, 10, 2, "allowed", id="inet6"),
        pytest.param("x86_64", X86, 41, 16, 3, "allowed", id="netlink"),
        pytest.param("x86_64", X86, 53, 1, 1, "allowed", id="a-connected-pair"),
        pytest.param("x86_64", X86, 53, 1, 0x80002, "refused", id="a-datagram-pair-with-flags"),
        pytest.param("x86_64", X86, 53, 1, 3, "refused", id="a-raw-pair"),
        pytest.param("x86_64", X86, 53, 1, 0x80003, "refused", id="a-raw-pair-with-flags"),
        pytest.param("x86_64", X86, 53, 1, 5, "allowed", id="a-pair-that-keeps-packets-apart"),
        pytest.param("x86_64", X86, 1, 1, 2, "allowed", id="anything-else"),
        pytest.param("x86_64", X86, 425, 0, 0, "refused", id="io-uring"),
        pytest.param("x86_64", X86, 0x40000000 + 41, 1, 1, "refused", id="x32-table"),
        pytest.param("x86_64", I386, 102, 1, 1, "refused", id="32-bit-table"),
        pytest.param("aarch64", ARM, 198, 1, 1, "refused", id="arm-unix"),
        pytest.param("aarch64", ARM, 199, 1, 2, "refused", id="arm-datagram-pair"),
        pytest.param("aarch64", ARM, 199, 1, 3, "refused", id="arm-raw-pair"),
        pytest.param("aarch64", ARM, 41, 1, 1, "allowed", id="arm-numbers-differ"),
    ],
)
def test_ac2_the_linux_filter_allows_only_sockets_that_stay_inside(
    machine: str, audit: int, call: int, first: int, second: int, answer: str
) -> None:
    program = sandbox._socket_filter(machine)
    assert verdict(program, audit=audit, call=call, first=first, second=second) == answer


def test_on_a_mac_the_check_runs_under_its_own_sandbox(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only the rules' text: whether macOS enforces them is what `ready` tries on each Mac."""
    monkeypatch.setattr(sys, "platform", "darwin")
    copy, room, secret = (tmp_path / name for name in ('co"py', "room", ".ssh"))
    for folder in (copy, room, secret):
        folder.mkdir()
    gone = tmp_path / "gone"
    with sandbox.box({}, ["/bin/sh", "-c", "true"], copy, room, [secret, gone]) as boxed:
        program, flag, profile, *rest = boxed.argv
    assert (program, flag, rest) == ("/usr/bin/sandbox-exec", "-p", ["/bin/sh", "-c", "true"])
    rules = profile.splitlines()
    refused = next(r for r in rules if r.startswith("(deny appleevent-send"))
    assert {"network*", "mach-lookup", "lsopen", "job-creation"} <= set(refused.strip("()").split())
    writes = [r for r in rules if "file-write*" in r]
    assert writes[0] == "(deny file-write*)"  # the later rule wins, so the allowed places follow
    escaped = str(copy).replace('"', '\\"')
    assert f'(subpath "{escaped}") (subpath "{room}")' in writes[1] and len(writes) == 2
    assert rules[-1] == f'(deny file-read* (subpath "{secret}"))'
    with sandbox.box({}, ["true"], copy, room, []) as boxed:
        assert "file-read*" not in boxed.argv[2]
