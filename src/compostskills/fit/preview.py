"""The plan of a fit test, shown before any agent runs: its arms, its tasks, its runs and its cost
ceiling, and any code in the skill the agent may run.

To make the plan, each task's setup and check run once on a clean copy, and a task whose check
already passes there is left out, since no arm could change it.
"""

import stat
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from compostskills import drift, manifest, remixes, snapshots
from compostskills.context import Context
from compostskills.errors import Refusal
from compostskills.fit import arms as fit_arms
from compostskills.fit import copies, sandbox
from compostskills.fit.tasks import Task, TasksFile
from compostskills.store import SnapshotId, Store
from compostskills.store import files as store_files

REPEATS = 2
CEILING_USD = 5.0
CHECKS_RUN = (
    "Checks run in a sandbox: no network, no databases or servers running outside it, and writes "
    "only in the copy and a temp folder."
)
NO_SETUP = (
    "The tasks file has no setup, so a check that downloads anything (as uv run may) always fails."
)
ALREADY_PASSES = "already passes before any agent runs, so it can't show a difference"


@dataclass(frozen=True)
class Arm:
    name: str  # "none", "upstream" or "remix"
    label: str  # how the preview and report show it
    skill_folder: Path | None  # what the agent gets as the skill; None for no skill
    snapshot: SnapshotId | None = None  # the upstream arm's snapshot
    without: str | None = None  # for a section arm: the top-level section taken out


@dataclass(frozen=True)
class Plan:
    target: str
    project: Path
    arms: list[Arm]
    tasks: list[Task]
    versions: dict[str, str]  # task name -> the full version its copies start at
    dropped: list[tuple[Task, str]]  # left out, with why
    repeats: int
    ceiling_usd: float
    code_files: list[str]
    tasks_id: str = ""  # the content id of the tasks file the plan was made from
    has_setup: bool = True
    skill: str = ""  # the upstream skill's name, which every arm's skill goes by in a run

    @property
    def runs(self) -> int:
        return len(self.arms) * len(self.tasks) * self.repeats


def _upstream_label(m: manifest.Manifest, skill: str, sid: SnapshotId) -> str:
    record = next((r for r in snapshots.for_skill(m, skill) if r.id == sid), None)
    if record is None:
        raise Refusal(
            f"The manifest {m.path} has no record of the snapshot of {skill} that a remix came "
            "from. Nothing ran."
        )
    if record.version:
        return f"upstream {skill}, version {record.version[:12]}"
    return f"upstream {skill}, as brought in from {record.source}"


def arms_for(ctx: Context, target: str) -> tuple[list[Arm], str]:
    """No skill, then upstream, then the remix when `target` names one; and the name of the
    upstream skill."""
    m = manifest.open(ctx)
    store = Store(ctx.home)
    none = Arm("none", "no skill", None)
    for remix in remixes.all(m, ctx.home):
        if remix.name == target:
            if not remix.origins:
                raise Refusal(
                    f"Remix '{remix.name}' records no sections it came from, so it has no "
                    "upstream to try it against. No agent ran."
                )
            # The snapshot the remix is recorded against: the newest its sections came from, since
            # advance moves only the sections upstream changed.
            order = [r.id for r in snapshots.for_skill(m, remix.skill)]
            taken = {o.snapshot for o in remix.origins}
            sid = max(taken, key=lambda s: order.index(s) if s in order else -1)
            upstream = Arm(
                "upstream", _upstream_label(m, remix.skill, sid), store.get(sid, remix.skill), sid
            )
            remixed = Arm("remix", f"your remix {remix.name}", remix.folder)
            return [none, upstream, remixed], remix.skill
    taken = snapshots.for_skill(m, target)
    if not taken:
        raise Refusal(
            f"No remix or skill named '{target}'. Bring a skill in with 'add', or name a remix. "
            "Nothing ran."
        )
    newest = taken[-1]
    folder = store.get(newest.id, target)
    upstream = Arm("upstream", _upstream_label(m, target, newest.id), folder, newest.id)
    return [none, upstream], target


def section_arms(whole: Arm) -> list[Arm]:
    """One arm per top-level section of `whole`'s SKILL.md, each with that section taken out."""
    assert whole.skill_folder is not None  # the remix or upstream arm always has a skill
    return [
        Arm(f"without {key}", f"without {key}", whole.skill_folder, without=key)
        for key in fit_arms.top_level(whole.skill_folder)
    ]


def _code_files(arms: list[Arm]) -> list[str]:
    """Each file any arm's skill holds that is code, by the rule update cards use."""
    found: set[str] = set()
    for arm in arms:
        if arm.skill_folder is None:
            continue
        for rel, path in store_files(arm.skill_folder):
            mode = path.stat().st_mode
            executable = bool(mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH))
            if drift.code_flag(rel, added=True, executable=executable):
                found.add(rel)
    return sorted(found)


def _versions(env: Mapping[str, str], project: Path, tasks: list[Task]) -> dict[str, str]:
    versions = {}
    for task in tasks:
        version = copies.version_of(env, project, task.start)
        if version is None and task.start is None:
            raise Refusal(
                f"{project} holds no saved versions, so a fit test can't make clean copies of "
                "it. Nothing ran."
            )
        if version is None:
            raise Refusal(
                f"The tasks file can't be used: task {task.name} starts at a version this "
                "project doesn't have. Nothing ran."
            )
        versions[task.name] = version
    return versions


def _passes_already(
    ctx: Context, tasks_file: TasksFile, task: Task, version: str, project: Path
) -> bool:
    with copies.fresh_copy(ctx.env, project, version) as copy:
        if not copies.set_up(ctx.env, copy, tasks_file):
            raise Refusal(
                f"The setup command in the tasks file failed in a clean copy of {project} at "
                f"version {version[:12]}, so every run would fail. Fix it and try again. "
                "No agent ran."
            )
        copies.put_checks(copy, tasks_file, task)
        return copies.run_check(ctx.env, copy, task.check, sandbox.private(ctx))


def plan(
    ctx: Context,
    target: str,
    tasks_file: TasksFile,
    project: Path,
    *,
    sections: bool,
    ceiling_usd: float,
    repeats: int = REPEATS,
) -> Plan:
    """What a fit test of `target` would run. Each task's check is tried once on a clean copy."""
    arms, skill = arms_for(ctx, target)
    if sections:
        arms += section_arms(arms[-1])
    versions = _versions(ctx.env, project, tasks_file.tasks)
    sandbox.ready(ctx.env)
    kept, dropped = [], []
    for task in tasks_file.tasks:
        if _passes_already(ctx, tasks_file, task, versions[task.name], project):
            dropped.append((task, ALREADY_PASSES))
        else:
            kept.append(task)
    if not kept:
        lines = "".join(f"\n  {task.name}: {why}" for task, why in dropped)
        raise Refusal(f"No task is left to run:{lines}\nNo agent ran.")
    return Plan(
        target=target,
        project=project,
        arms=arms,
        tasks=kept,
        versions={t.name: versions[t.name] for t in kept},
        dropped=dropped,
        repeats=repeats,
        ceiling_usd=ceiling_usd,
        code_files=_code_files(arms),
        skill=skill,
        has_setup=tasks_file.setup is not None,
        tasks_id=tasks_file.content_id,
    )


def text(p: Plan) -> str:
    """The preview a person reads before confirming."""
    lines = [f"Fit test of {p.target} on {p.project}", ""]
    lines.append(f"Arms, each running every task {p.repeats} times:")
    lines += [f"  {arm.label}" for arm in p.arms]
    lines.append("Tasks:")
    lines += [f"  {task.name}" for task in p.tasks]
    if p.dropped:
        lines.append("Left out:")
        lines += [f"  {task.name}: {why}" for task, why in p.dropped]
    if p.code_files:
        lines.append("This skill holds code the agent may run:")
        lines += [f"  {rel}" for rel in p.code_files]
    lines += ["", CHECKS_RUN]
    if not p.has_setup:
        lines.append(NO_SETUP)
    lines += [f"{p.runs} runs in all. Spending stops at ${p.ceiling_usd:.2f}."]
    return "\n".join(lines)
