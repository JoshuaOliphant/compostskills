"""Throwaway copies of a project, made from the files its history holds at one version.

A copy never comes from the folder itself, so files the person hasn't saved to the project's
history (an edit in progress, a `.env`) never reach it, and it has no link back to anywhere the
project's history is sent. The tasks file and the checks folder are taken out of every copy;
`put_checks` puts a task's own checks in only once the work they judge is done. After that,
nothing from the copy runs outside the sandbox: `run_check` is the only way to run a check.
"""

import contextlib
import io
import os
import shutil
import signal
import subprocess
import tarfile
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path

from compostskills.errors import Refusal
from compostskills.fit import sandbox
from compostskills.fit.tasks import CHECKS, FILE, Task, TasksFile
from compostskills.upstream import OLDEST_GIT
from compostskills.upstream.github import EXACT, REPO_ENV

GIT_SECONDS = 120
# How long a setup or check command may take before it counts as failed.
COMMAND_SECONDS = 15 * 60


def _git(env: Mapping[str, str], project: Path, *args: str) -> subprocess.CompletedProcess:
    exe = shutil.which("git", path=env.get("PATH", ""))
    if exe is None:
        raise Refusal("A fit test needs git to copy the project, and git is not installed.")
    kept = {k: v for k, v in env.items() if k not in REPO_ENV}
    try:
        return subprocess.run(
            [exe, "-C", str(project), *EXACT, *args],
            capture_output=True,
            check=False,
            env=kept | {"GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"},
            stdin=subprocess.DEVNULL,
            timeout=GIT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        raise Refusal(
            f"Reading {project}'s saved files took more than {GIT_SECONDS} seconds. No agent ran."
        ) from None


def version_of(env: Mapping[str, str], project: Path, start: str | None) -> str | None:
    """The full version `start` names in the project's history (its newest when None), or None."""
    wanted = f"{start or 'HEAD'}^{{commit}}"
    found = _git(env, project, "rev-parse", "--verify", "--quiet", "--end-of-options", wanted)
    if found.returncode == 0:
        return found.stdout.decode().strip()
    said = found.stderr.decode(errors="replace")
    if found.returncode == 1 and not said.strip() or "not a git repository" in said:
        return None  # no such version, or no history at all
    raise Refusal(f"git couldn't read {project}'s saved versions: {_why(said)}. No agent ran.")


def _why(said: str) -> str:
    """What git's complaint means for the person, in plain words; git's own text can hold words
    and versions they shouldn't have to read."""
    if "unknown option" in said:
        return f"this git is too old, and a fit test needs git {OLDEST_GIT} or newer"
    if "dubious ownership" in said:
        return (
            "another user owns the folder, so git won't read it until git's safe.directory "
            "setting allows it"
        )
    return "check that git can read the folder, then try again"


@contextmanager
def fresh_copy(env: Mapping[str, str], project: Path, version: str) -> Iterator[Path]:
    """A new folder holding the project's files at `version`, removed when the block ends."""
    folder = Path(tempfile.mkdtemp(prefix="compostskills-fit-")).resolve()
    try:
        archive = _git(env, project, "archive", "--format=tar", version)
        if archive.returncode != 0:
            raise Refusal(
                f"The files of {project} at version {version[:12]} could not be read. No agent ran."
            )
        with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
            try:
                tar.extractall(folder, filter="data")
            except tarfile.FilterError as error:
                where = error.tarinfo.name
                raise Refusal(
                    f"A clean copy of {project} can't be made: {where} is a link a copy can't "
                    "keep (it leads outside the project, or names its target by a full path). "
                    "No agent ran."
                ) from None
        (folder / FILE).unlink(missing_ok=True)
        shutil.rmtree(folder / CHECKS, ignore_errors=True)
        yield folder
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def put_checks(copy: Path, tasks_file: TasksFile, task: Task) -> None:
    """Lay the task's own check files into the copy, over whatever is there. A link the agent
    left on the way is replaced, never followed, so no check file lands outside the copy."""
    if tasks_file.checks_dir is None:
        return
    own = tasks_file.checks_dir / task.name
    if own.is_dir():
        for source in own.iterdir():
            _lay(source, copy / source.name)


def _lay(source: Path, target: Path) -> None:
    folder = target.is_dir() and not target.is_symlink()
    if folder and not source.is_dir():
        shutil.rmtree(target)
    elif not folder:
        target.unlink(missing_ok=True)
    if source.is_dir():
        target.mkdir(exist_ok=True)
        for inner in source.iterdir():
            _lay(inner, target / inner.name)
    else:
        shutil.copy2(source, target)


def own_files(copy: Path) -> None:
    """Give the copy files of its own where setup linked them to files outside. A package manager
    can share one stored file between its cache and every project (uv does on Linux), and a write
    to the copy's name for it would change them all."""
    for where, _, names in os.walk(copy):
        for name in names:
            path = Path(where, name)
            if path.is_symlink() or path.stat().st_nlink == 1:
                continue
            try:
                handle, fresh = tempfile.mkstemp(dir=where)
                os.close(handle)
                shutil.copy2(path, fresh)
                os.replace(fresh, path)
            except OSError:
                raise Refusal(
                    f"The setup command links {path.relative_to(copy)} to a file outside the "
                    "copy, and a fit test couldn't give the copy one of its own. Have setup copy "
                    "it instead."
                ) from None


def set_up(env: Mapping[str, str], copy: Path, tasks_file: TasksFile) -> bool:
    """Whether the person's setup command, if there is one, succeeds in a copy no agent has
    touched. It runs as the person, with their network, so what a check needs can be fetched."""
    if tasks_file.setup and not _succeeds(env, copy, ["/bin/sh", "-c", tasks_file.setup]):
        return False
    own_files(copy)
    return True


def run_check(env: Mapping[str, str], copy: Path, command: str, private: Sequence[Path]) -> bool:
    """Whether a task's check command succeeds in the copy, in the sandbox: the files it runs may
    be the agent's. Its temp folder, and the caches of two tools that can't work without writing
    theirs (uv and Go), are its own and go when it ends."""
    with tempfile.TemporaryDirectory(prefix="compostskills-check-") as where:
        room = Path(where).resolve()
        rooms = {"TMPDIR": where, "TMP": where, "TEMP": where}
        caches = {"UV_CACHE_DIR": f"{where}/uv", "GOCACHE": f"{where}/go"}
        with sandbox.box(env, ["/bin/sh", "-c", command], copy, room, private) as boxed:
            return _succeeds({**env, **rooms, **caches}, copy, boxed.argv, boxed.fds)


def _succeeds(
    env: Mapping[str, str], copy: Path, argv: list[str], fds: tuple[int, ...] = ()
) -> bool:
    """Whether a command succeeds in the copy within the time allowed. Its output is kept from
    the screen. It runs in a process group of its own, so everything it started stops with it."""
    kept = {k: v for k, v in env.items() if k not in REPO_ENV}
    process = subprocess.Popen(
        argv,
        cwd=copy,
        env=kept,
        pass_fds=fds,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        return process.wait(timeout=COMMAND_SECONDS) == 0
    except subprocess.TimeoutExpired:
        return False
    finally:  # done, out of time or interrupted: nothing it started may outlive it
        stop_group(process)


def stop_group(process: subprocess.Popen) -> None:
    """Stop a process started in a group of its own, and everything it started."""
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGKILL)
    process.wait()
