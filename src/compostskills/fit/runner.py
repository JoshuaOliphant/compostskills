"""One run of a fit test: the person's own Claude Code works one task in one fresh copy, with one
arm's skill or none, then the task's check command says whether it passed.

The agent runs as `claude -p` in a room of its own: a fresh home, settings folder and temp folder
for every run, no personal skills, plugins, settings or tool servers, reads and writes kept to the
copy, its shell sandboxed with no network, and the only skill on offer the arm's own. The login is
the person's: their credentials file is copied in for the run and goes when the run ends.
"""

import contextlib
import json
import os
import shutil
import signal
import subprocess
import tempfile
import time
from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from compostskills.context import Context
from compostskills.errors import Refusal
from compostskills.fit import copies
from compostskills.fit.preview import Arm
from compostskills.fit.tasks import Task, TasksFile
from compostskills.upstream.github import REPO_ENV

Outcome = Literal["pass", "fail", "error", "not run"]
TOOLS = "Read,Edit,Write,Glob,Grep,Bash,Skill"
MAX_TURNS = 30
AGENT_SECONDS = 20 * 60
CREDENTIALS = ".credentials.json"
SIGNED_OUT = "authentication_failed"


@dataclass(frozen=True)
class Limits:
    budget_usd: float  # what is left of the ceiling; the run stops itself past it
    seconds: int
    max_turns: int = MAX_TURNS


@dataclass(frozen=True)
class RunResult:
    arm: str
    task: str
    repeat: int
    outcome: Outcome
    cost_usd: float | None  # as the run reported it; None when it reported none
    seconds: float
    files_read: list[str] = field(default_factory=list)  # the skill's files the agent opened
    why: str = ""  # for an error or a run that didn't happen
    model: str | None = None


class SignedOut(Exception):
    """The agent couldn't sign in to the model service, so no run can work."""


@dataclass
class _Agent:
    finished: bool = False  # the agent ended on its own terms, not on a model service error
    signed_out: bool = False
    cost_usd: float | None = None
    model: str | None = None
    files_read: list[str] = field(default_factory=list)
    why: str = ""


def _rule_path(folder: Path) -> str:
    """A permission rule's form of everything under an absolute folder."""
    return f"//{folder.as_posix().lstrip('/')}/**"


def _settings(copy: Path, root: Path) -> dict[str, Any]:
    """Reads and writes inside the copy (and the run's own temp folder), nothing of the person's
    home, and a shell that runs sandboxed with no network or not at all."""
    inside = [_rule_path(copy), _rule_path(root / "tmp")]
    return {
        "permissions": {
            "allow": [f"{tool}({path})" for tool in ("Read", "Edit", "Write") for path in inside],
            "deny": [f"Read({_rule_path(root / 'config')})"],
        },
        "sandbox": {
            "enabled": True,
            "failIfUnavailable": True,
            "autoAllowBashIfSandboxed": True,
            "allowUnsandboxedCommands": False,
            "network": {"allowedDomains": []},
        },
    }


def _skill_plugin(root: Path, arm: Arm, name: str) -> Path | None:
    """The arm's skill as a plugin folder holding that one skill, or None for no skill."""
    if arm.skill_folder is None:
        return None
    plugin = root / "skill"
    (plugin / ".claude-plugin").mkdir(parents=True)
    (plugin / ".claude-plugin" / "plugin.json").write_text(
        json.dumps({"name": name, "version": "0.0.0"})
    )
    shutil.copytree(arm.skill_folder, plugin / "skills" / name, symlinks=False)
    return plugin


def _child_env(ctx: Context, root: Path) -> dict[str, str]:
    kept = {k: v for k, v in ctx.env.items() if k not in REPO_ENV}
    rooms = {"HOME": root / "home", "CLAUDE_CONFIG_DIR": root / "config", "TMPDIR": root / "tmp"}
    for folder in rooms.values():
        folder.mkdir(mode=0o700)
    real_config = ctx.env.get("CLAUDE_CONFIG_DIR") or str(ctx.user_home / ".claude")
    credentials = Path(real_config) / CREDENTIALS
    if credentials.is_file():
        shutil.copyfile(credentials, rooms["CLAUDE_CONFIG_DIR"] / CREDENTIALS)
        (rooms["CLAUDE_CONFIG_DIR"] / CREDENTIALS).chmod(0o600)
    rooms_env = {k: str(v) for k, v in rooms.items()}
    return kept | rooms_env | {"TMP": rooms_env["TMPDIR"], "TEMP": rooms_env["TMPDIR"]}


def _messages(stream: Path) -> Iterator[dict[str, Any]]:
    with stream.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            with contextlib.suppress(json.JSONDecodeError):
                message = json.loads(line)
                if isinstance(message, dict):
                    yield message


def _skill_file(path: object, skill: Path | None) -> str | None:
    if skill is None or not isinstance(path, str):
        return None
    with contextlib.suppress(ValueError):
        return Path(os.path.normpath(path)).relative_to(skill).as_posix()
    return None


def _read(stream: Path, skill: Path | None) -> _Agent:
    agent = _Agent(why="the agent stopped without a result")
    for message in _messages(stream):
        kind = message.get("type")
        if kind == "system" and message.get("subtype") == "init":
            model = message.get("model")
            agent.model = model if isinstance(model, str) else None
        elif kind == "assistant":
            if message.get("error") == SIGNED_OUT:
                agent.signed_out = True
            content = (message.get("message") or {}).get("content") or []
            for block in content if isinstance(content, list) else []:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    opened = _skill_file((block.get("input") or {}).get("file_path"), skill)
                    if opened and opened not in agent.files_read:
                        agent.files_read.append(opened)
        elif kind == "result":
            cost = message.get("total_cost_usd")
            agent.cost_usd = None
            if isinstance(cost, int | float) and not isinstance(cost, bool):
                agent.cost_usd = float(cost)
            broke = message.get("is_error") and message.get("terminal_reason") == "api_error"
            agent.finished = not broke
            agent.why = "the model service returned an error" if broke else ""
    return agent


def _start(
    argv: list[str], copy: Path, env: dict[str, str], prompt: Path, stream: Path, seconds: int
) -> int:
    """Run the agent to the end, or stop it and everything it started when time runs out."""
    with prompt.open("rb") as stdin, stream.open("wb") as stdout:
        process = subprocess.Popen(
            argv,
            cwd=copy,
            env=env,
            stdin=stdin,
            stdout=stdout,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        try:
            return process.wait(timeout=seconds)
        except subprocess.TimeoutExpired:
            _stop(process)
            raise
        except BaseException:  # an interrupt from the person: nothing it started may outlive it
            _stop(process)
            raise


def _stop(process: subprocess.Popen) -> None:
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGKILL)
    process.wait()


def _duration(seconds: int) -> str:
    return f"{seconds // 60} minutes" if seconds >= 120 else f"{seconds} seconds"


def _agent(ctx: Context, copy: Path, arm: Arm, task: Task, limits: Limits, name: str) -> _Agent:
    claude = claude_path(ctx.env)
    with tempfile.TemporaryDirectory(prefix="compostskills-run-") as where:
        root = Path(where)
        env = _child_env(ctx, root)
        plugin = _skill_plugin(root, arm, name)
        settings = root / "settings.json"
        settings.write_text(json.dumps(_settings(copy, root)))
        prompt = root / "prompt.txt"
        prompt.write_text(task.prompt, encoding="utf-8")
        argv = [
            claude,
            "-p",
            "--output-format=stream-json",
            "--verbose",
            f"--max-turns={limits.max_turns}",
            f"--max-budget-usd={max(limits.budget_usd, 0.01):.2f}",
            "--permission-mode=dontAsk",
            "--setting-sources=user",
            "--strict-mcp-config",
            "--no-session-persistence",
            f"--tools={TOOLS}",
            f"--settings={settings}",
        ]
        if plugin is not None:
            argv.append(f"--plugin-dir={plugin}")
        stream = root / "stream.jsonl"
        try:
            _start(argv, copy, env, prompt, stream, limits.seconds)
        except subprocess.TimeoutExpired:
            agent = _read(stream, None)
            agent.finished = False
            agent.why = f"the agent took longer than {_duration(limits.seconds)}"
            return agent
        skill = (plugin / "skills" / name).resolve() if plugin is not None else None
        return _read(stream, skill)


def claude_path(env: Mapping[str, str]) -> str:
    found = shutil.which("claude", path=env.get("PATH", ""))
    if found is None:
        raise Refusal("A fit test runs your Claude Code, and the claude command isn't installed.")
    return found


def _hide(copy: Path, names: Collection[str]) -> None:
    """Take any copy of the tested skill out of the project's own skills folders."""
    for skills in (copy / ".claude" / "skills", copy / ".agents" / "skills"):
        for name in names:
            target = skills / name
            if target.is_symlink() or target.is_file():
                target.unlink()
            elif target.is_dir():
                shutil.rmtree(target)


def run_one(
    ctx: Context,
    copy: Path,
    arm: Arm,
    task: Task,
    limits: Limits,
    *,
    tasks_file: TasksFile,
    repeat: int,
    skill_name: str,
    hidden: Collection[str] = (),
) -> RunResult:
    """Run `task` once in `copy` with `arm`'s skill, then judge it by the task's check.

    Raises SignedOut when the agent can't sign in. A run whose agent stopped on a model service
    error comes back as "error", without its check run.
    """
    _hide(copy, {skill_name, *hidden})
    if tasks_file.setup and not copies.run_command(ctx.env, copy, tasks_file.setup):
        return RunResult(arm.name, task.name, repeat, "error", 0.0, 0.0, why="the setup failed")
    began = time.monotonic()
    agent = _agent(ctx, copy, arm, task, limits, skill_name)
    seconds = round(time.monotonic() - began, 1)
    if agent.signed_out:
        raise SignedOut("the agent couldn't sign in to the model service")

    def result(outcome: Outcome, why: str = "") -> RunResult:
        return RunResult(
            arm.name, task.name, repeat, outcome, agent.cost_usd, seconds,
            agent.files_read, why, agent.model,
        )  # fmt: skip

    if not agent.finished:
        return result("error", agent.why)
    copies.put_checks(copy, tasks_file, task)
    passed = copies.run_command(ctx.env, copy, task.check)
    return result("pass" if passed else "fail")
