"""Throwaway copies of a project, made from the files its history holds at one version.

A copy never comes from the folder itself, so files the person hasn't saved to the project's
history (an edit in progress, a `.env`) never reach it, and it has no link back to anywhere the
project's history is sent. The tasks file and the checks folder are taken out of every copy;
`put_checks` puts a task's own checks in only once the work they judge is done.
"""

import contextlib
import io
import os
import shutil
import signal
import subprocess
import tarfile
import tempfile
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path

from compostskills.errors import Refusal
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
    """Lay the task's own check files into the copy, over whatever is there."""
    if tasks_file.checks_dir is None:
        return
    own = tasks_file.checks_dir / task.name
    if own.is_dir():
        shutil.copytree(own, copy, dirs_exist_ok=True)


def run_command(env: Mapping[str, str], copy: Path, command: str) -> bool:
    """Whether a person's own setup or check command succeeds in the copy, within the time
    allowed. Its output is kept from the screen. The command runs in a process group of its own,
    so everything it started stops with it when time runs out."""
    kept = {k: v for k, v in env.items() if k not in REPO_ENV}
    process = subprocess.Popen(
        command,
        shell=True,
        cwd=copy,
        env=kept,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        return process.wait(timeout=COMMAND_SECONDS) == 0
    except subprocess.TimeoutExpired:
        stop_group(process)
        return False
    except BaseException:  # an interrupt from the person: nothing it started may outlive it
        stop_group(process)
        raise


def stop_group(process: subprocess.Popen) -> None:
    """Stop a process started in a group of its own, and everything it started."""
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGKILL)
    process.wait()
