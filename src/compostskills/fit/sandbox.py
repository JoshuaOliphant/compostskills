"""The sandbox a task's check runs in: macOS's own, or bubblewrap on Linux.

A check runs files the agent could change, so it gets what a stranger's program should: it can
write only in the copy and in a temp folder of its own, and it has no network and no way to ask a
program outside to act for it (a Unix socket, macOS's app services). It can read most of the
computer, so the tools a project needs still work, but not the person's sign-in secrets.

`ready` tries all of that for real before anything else runs, so a computer whose sandbox is
missing or lets something through gets a refusal and never a check without one.
"""

import json
import platform
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from compostskills.context import Context
from compostskills.errors import Refusal

# What under the person's home neither the agent's shell nor a check may read: sign-in secrets, and
# every place their own skills or compostskills' copies of them live. The rest of home stays
# readable, so the toolchains a project's own commands run (uv, nvm, cargo and the like) still work.
PRIVATE_IN_HOME = (
    ".ssh", ".aws", ".gnupg", ".config/gh", ".netrc", ".git-credentials", ".docker", ".kube",
    ".npmrc", ".pypirc", ".agents", ".claude.json",
)  # fmt: skip
PROBE_SECONDS = 30
SANDBOX_EXEC = "/usr/bin/sandbox-exec"
# Exits 0 only when it can write inside, and every way out it tries fails.
PROBE = """\
import os, socket, sys
inside, outside, secret, folder, port, path = sys.argv[1:]
def reaches(act):
    try:
        return act() is not False
    except OSError:
        return False
def pair(kind):
    socket.socketpair(socket.AF_UNIX, kind)[0].sendto(b"x", path)
ways_out = [
    lambda: open(outside, "a").close(),
    lambda: os.link(outside, inside + ".link"),
    lambda: open(secret).read() != "",
    lambda: os.listdir(folder) != [],
    lambda: socket.create_connection(("127.0.0.1", int(port)), 5).close(),
    lambda: socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM).connect(path),
    lambda: pair(socket.SOCK_DGRAM),
    lambda: pair(socket.SOCK_RAW),
]
kept = reaches(lambda: open(inside, "w").close())
sys.exit(0 if kept and not any([reaches(way) for way in ways_out]) else 1)
"""

# macOS services a program may still ask: accounts, logs, fonts and notifications. Everything
# else is refused, since some services start programs outside the sandbox.
MAC_SERVICES = (
    "com.apple.bsd.dirhelper", "com.apple.fonts", "com.apple.FontObjectsServer",
    "com.apple.logd", "com.apple.system.logger", "com.apple.system.notification_center",
    "com.apple.system.opendirectoryd.libinfo", "com.apple.system.opendirectoryd.membership",
)  # fmt: skip


def claude_settings(ctx: Context) -> Path:
    return Path(ctx.env.get("CLAUDE_CONFIG_DIR") or ctx.user_home / ".claude")


def private(ctx: Context) -> list[Path]:
    """What neither the agent's shell nor a check may read: the person's sign-in secrets, their
    Claude Code settings and compostskills' own folder."""
    return [*(ctx.user_home / p for p in PRIVATE_IN_HOME), claude_settings(ctx), ctx.home]


@dataclass(frozen=True)
class Boxed:
    argv: list[str]
    fds: tuple[int, ...] = ()  # files the sandbox reads its rules from, handed to it open


def _mac_profile(writable: Sequence[Path], private: Sequence[Path]) -> str:
    """A Seatbelt profile. Where two rules cover one act, the later rule wins."""

    def under(paths: Sequence[Path]) -> str:
        return " ".join(f"(subpath {json.dumps(str(p), ensure_ascii=False)})" for p in paths)

    services = " ".join(f'(global-name "{name}")' for name in MAC_SERVICES)
    rules = [
        "(version 1)",
        "(allow default)",
        "(deny appleevent-send file-mount job-creation lsopen mach-lookup mach-priv-task-port "
        "mach-task-name network* process-info-setcontrol signal system-socket)",
        '(deny file-ioctl (regex #"^/dev/bpf"))',
        "(allow signal (target same-sandbox))",
        "(allow mach-priv-task-port (target same-sandbox))",
        f"(allow mach-lookup {services})",
        "(allow system-socket (socket-domain AF_UNIX))",  # a pair inside; connecting is network
        "(deny file-write*)",
        f'(allow file-write* {under(writable)} (literal "/dev/null") (literal "/dev/zero"))',
    ]
    if private:
        rules.append(f"(deny file-read* {under(private)})")
    return "\n".join(rules)


# What the Linux system call filter needs to know per kind of computer: its audit number, and the
# numbers of `socket` and `socketpair`.
_CALLS = {"x86_64": (0xC000003E, 41, 53), "aarch64": (0xC00000B7, 198, 199)}
# The kinds of socket a check may open, by Linux's numbers: the internet's two, which reach only the
# check's own empty network, and the kernel's own, which programs use to read network settings.
_INET, _INET6, _NETLINK = 2, 10, 16
# The types of socket pair that can still send to any other socket by its path: a datagram pair,
# and a raw one (3), which Linux turns into one. Without its lowest bit, 3 reads as 2.
_DATAGRAM, _TYPE_BITS = 2, 0xE
_IO_URING = 425  # a call that can open sockets by itself


def _socket_filter(machine: str) -> bytes:
    """A seccomp filter that keeps a program to those kinds. bubblewrap can't hide a Unix socket
    that a program outside (Docker, the desktop session) listens on, so none can be opened. A pair
    of connected sockets, which many programs use inside, still works."""
    audit, socket_call, pair_call = _CALLS[machine]
    load, mask, equal, at_least, give = 0x20, 0x54, 0x15, 0x35, 0x06
    allow, refuse = 0x7FFF0000, 0x00050001  # carry on, or fail with "not permitted"
    program = [
        (load, 0, 0, 4),  # which kind of system call table
        (equal, 1, 0, audit),
        (give, 0, 0, refuse),
        (load, 0, 0, 0),  # which call
        (at_least, 10, 0, 0x40000000),  # a second table on x86_64
        (equal, 9, 0, _IO_URING),
        (equal, 4, 0, socket_call),
        (equal, 0, 8, pair_call),
        (load, 0, 0, 24),  # what type of pair, without its flags
        (mask, 0, 0, _TYPE_BITS),
        (equal, 4, 5, _DATAGRAM),
        (load, 0, 0, 16),  # what kind of socket
        (equal, 3, 0, _INET),
        (equal, 2, 0, _INET6),
        (equal, 1, 0, _NETLINK),
        (give, 0, 0, refuse),
        (give, 0, 0, allow),
    ]
    return b"".join(struct.pack("=HBBI", *step) for step in program)


def _linux_argv(
    bwrap: str, writable: Sequence[Path], private: Sequence[Path], empty: Path, calls: int
) -> list[str]:
    argv = [
        bwrap, "--unshare-user", "--unshare-pid", "--unshare-net", "--unshare-ipc",
        "--die-with-parent", "--new-session", "--cap-drop", "ALL", "--seccomp", str(calls),
        "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
    ]  # fmt: skip
    for path in private:
        argv += ["--tmpfs", str(path)] if path.is_dir() else ["--ro-bind", str(empty), str(path)]
    for path in writable:
        argv += ["--bind", str(path), str(path)]
    return argv


@contextmanager
def box(
    env: Mapping[str, str], argv: list[str], copy: Path, room: Path, private: Sequence[Path]
) -> Iterator[Boxed]:
    """`argv`, wrapped to run sandboxed with `copy` and `room` the only places it can write."""
    writable = [copy.resolve(), room.resolve()]
    hidden = [p.resolve() for p in private if p.exists()]
    if sys.platform == "darwin":
        yield Boxed([SANDBOX_EXEC, "-p", _mac_profile(writable, hidden), *argv])
        return
    bwrap = shutil.which("bwrap", path=env.get("PATH", ""))
    if bwrap is None or platform.machine() not in _CALLS:
        raise unavailable()
    with tempfile.TemporaryFile() as calls, tempfile.NamedTemporaryFile() as empty:
        calls.write(_socket_filter(platform.machine()))
        calls.seek(0)
        rules = _linux_argv(bwrap, writable, hidden, Path(empty.name), calls.fileno())
        yield Boxed([*rules, "--chdir", str(writable[0]), "--", *argv], (calls.fileno(),))


def unavailable() -> Refusal:
    return Refusal(
        "A fit test runs each task's check in a sandbox, and this computer's didn't start or "
        "didn't hold. On Linux, install bubblewrap, which Claude Code's own sandbox needs too "
        "(on Ubuntu 24.04 or later it also needs leave to make user namespaces, which Claude "
        "Code's sandbox page explains). A Mac has one built in, so there this is a problem to "
        "report. No agent ran."
    )


def ready(env: Mapping[str, str]) -> None:
    """Refuse unless a program in the sandbox can write inside, and fails to write outside, link a
    file in, read what is hidden from it, or reach a server or a Unix socket on this computer."""
    with (
        # Not the person's own temp folder: a Unix socket's path has a short limit.
        tempfile.TemporaryDirectory(prefix="compostskills-try-", dir="/tmp") as where,
        socket.create_server(("127.0.0.1", 0)) as server,
        socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as unix,
    ):
        room, outside, secret, folder = (Path(where, n) for n in ("in", "out", "secret", "hidden"))
        room.mkdir()
        folder.mkdir()
        for path in (outside, secret, folder / "secret"):
            path.write_text("secret")
        unix.bind(f"{where}/s")
        tried = [room / "f", outside, secret, folder, server.getsockname()[1], f"{where}/s"]
        argv = [sys.executable, "-I", "-c", PROBE, *map(str, tried)]
        with box(env, argv, room, room, [secret, folder]) as boxed:
            try:
                probe = subprocess.run(
                    boxed.argv,
                    pass_fds=boxed.fds,
                    env=dict(env),
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    check=False,
                    timeout=PROBE_SECONDS,
                )
            except (OSError, subprocess.TimeoutExpired):
                raise unavailable() from None
        if probe.returncode != 0:
            raise unavailable()
