"""The tasks file: what a fit test asks the agent to do in a project, and how each try is checked.

It lives at `<project>/.compostskills/tasks.toml`:

    setup = "uv sync"    # optional: runs in each copy before anything else, with your network

    [[task]]
    name = "week-dates"
    prompt = "Make parse_date accept ISO week dates such as 2026-W51-5."
    check = "uv run --no-sync pytest tests/test_week_dates.py"
    start = "4f2a9c1e07b3"    # optional: the version the copy starts at; the newest if left out

Files only the check should see go under `.compostskills/checks/<task name>/`, laid out as they
go into the copy. The agent never sees them or the tasks file.

A check runs after the agent, on files the agent may have changed, so it runs in a sandbox: no
network, and writes only in the copy and a temp folder. What it needs to download goes in `setup`,
and `--no-sync` keeps uv from trying to fetch more.
"""

import hashlib
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from compostskills.errors import Refusal

FOLDER = ".compostskills"
FILE = f"{FOLDER}/tasks.toml"
CHECKS = f"{FOLDER}/checks"
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")

EXAMPLE = """\
setup = "uv sync"

[[task]]
name = "week-dates"
prompt = "Make parse_date accept ISO week dates such as 2026-W51-5."
check = "uv run --no-sync pytest tests/test_week_dates.py"

[[task]]
name = "retry-uploads"
prompt = "Retry a failed upload three times before giving up."
check = "uv run --no-sync pytest tests/test_upload.py -k retry"
"""


@dataclass(frozen=True)
class Task:
    name: str
    prompt: str
    check: str
    start: str | None


@dataclass(frozen=True)
class TasksFile:
    tasks: list[Task]
    setup: str | None
    checks_dir: Path | None
    content_id: str  # of the tasks file's bytes, so a fit record says which tasks it ran


def _refuse(problem: str) -> Refusal:
    return Refusal(f"The tasks file can't be used: {problem}. Nothing ran.")


def _text(table: dict, key: str) -> str | None:
    value = table.get(key)
    return value if isinstance(value, str) and value.strip() else None


def _task(table: object) -> Task:
    if not isinstance(table, dict):
        raise _refuse("each task must be a [[task]] table")
    name = _text(table, "name")
    if name is None:
        raise _refuse("a task has no name")
    if not _NAME.fullmatch(name):
        raise _refuse(
            f"'{name}' can't be a task name: use letters, digits, '.', '_' and '-', "
            "starting with a letter or digit"
        )
    prompt = _text(table, "prompt")
    if prompt is None:
        raise _refuse(f"task {name} has no prompt")
    check = _text(table, "check")
    if check is None:
        raise _refuse(f"task {name} has no check command")
    start = table.get("start")
    if start is not None and _text(table, "start") is None:
        raise _refuse(f"task {name} has a start that isn't a version")
    return Task(name, prompt, check, start)


def load(project: Path) -> TasksFile:
    """The project's tasks, checked, or a refusal that says what to fix."""
    path = project / FILE
    if not path.is_file():
        raise Refusal(
            f"No tasks file at {path}. A fit test runs your own tasks, each a prompt for the "
            f"agent and a command that checks its work. Write one like this and try again:\n\n"
            f"{EXAMPLE}"
        )
    data = path.read_bytes()
    try:
        doc = tomllib.loads(data.decode("utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise Refusal(f"The tasks file can't be read: {error}. Nothing ran.") from None
    tables = doc.get("task", [])
    if not isinstance(tables, list):
        raise _refuse("each task must be a [[task]] table")
    tasks = [_task(t) for t in tables]
    if not tasks:
        raise _refuse("it holds no tasks")
    seen: set[str] = set()
    for task in tasks:
        if task.name in seen:
            raise _refuse(f"two tasks are named {task.name}")
        seen.add(task.name)
    setup = doc.get("setup")
    if setup is not None and _text(doc, "setup") is None:
        raise _refuse("setup must be one command")
    checks = project / CHECKS
    return TasksFile(
        tasks=tasks,
        setup=setup,
        checks_dir=checks if checks.is_dir() else None,
        content_id="sha256:" + hashlib.sha256(data).hexdigest(),
    )
