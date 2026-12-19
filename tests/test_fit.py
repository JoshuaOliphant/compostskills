"""`compostskills fit` up to its preview: the tasks file, tasks that already pass, the arms, the
runs and the cost ceiling, and the confirm step (OLI-533 AC-1 to AC-7, built in OLI-535)."""

import os
import subprocess
import time
import tomllib
from collections.abc import Callable
from pathlib import Path

import pytest
import tomlkit

from compostskills.errors import REFUSED, Refusal
from compostskills.fit import copies, preview
from compostskills.fit.tasks import EXAMPLE
from tests.conftest import CliResult, RunCli, make_skill, tree_state
from tests.fixtures.acme import SKILL_X, acme, ok, v
from tests.fixtures.repos import commit, git

NOT_BUILT = "Running isn't built yet: this version of compostskills stops after the preview."


def task(name: str, check: str, *, start: str | None = None) -> str:
    begin = f'start = "{start}"\n' if start else ""
    return f'[[task]]\nname = "{name}"\nprompt = "Do {name}."\ncheck = "{check}"\n{begin}'


# Three tasks no clean copy passes: none of them has done its work yet.
FAILING = "".join(task(f"t{n}", f"test -f done-{n}") for n in (1, 2, 3))


def make_project(root: Path, tasks_toml: str | None = FAILING) -> Path:
    """A project folder with one saved version holding app.txt, and an unsaved tasks file."""
    project = root / "app"
    project.mkdir()
    git(project, "init", "--quiet", "--initial-branch", "main")
    commit(project, {"app.txt": "v1\n"})
    if tasks_toml is not None:
        write_tasks(project, tasks_toml)
    return project


def write_tasks(project: Path, tasks_toml: str | bytes) -> None:
    path = project / ".compostskills" / "tasks.toml"
    path.parent.mkdir(exist_ok=True)
    if isinstance(tasks_toml, bytes):
        path.write_bytes(tasks_toml)
    else:
        path.write_text(tasks_toml)


@pytest.fixture
def made(upstreams: Path, run: RunCli, tmp_path: Path) -> Path:
    """acme/skills brought in, with remix `myx` of skill `x` (which holds an executable run.sh)."""
    return acme(upstreams, run, tmp_path)


def fit(run: RunCli, project: Path, *more: str, target: str = "myx", answer: str = "") -> CliResult:
    return run("fit", target, "--project", str(project), *more, answer=answer)


# AC-1: a fit test with no tasks file is refused


def test_ac1_no_tasks_file_is_refused_with_an_example(
    made: Path, run: RunCli, tmp_path: Path
) -> None:
    project = make_project(tmp_path, tasks_toml=None)
    result = fit(run, project)
    assert result.code == REFUSED
    assert f"No tasks file at {project / '.compostskills' / 'tasks.toml'}." in result.err
    assert EXAMPLE in result.err
    assert [t["name"] for t in tomllib.loads(EXAMPLE)["task"]] == ["week-dates", "retry-uploads"]
    assert result.out == ""


# AC-2: a task that already passes on a clean copy is left out


def _passes(project: Path) -> str:
    return task("t0", "true")


def _hidden_check(project: Path) -> str:
    checks = project / ".compostskills" / "checks" / "t0"
    checks.mkdir(parents=True)
    (checks / "expected.txt").write_text("here\n")
    return task("t0", "test -f expected.txt")


def _tasks_file_saved(project: Path) -> str:
    """The tasks file and a checks folder saved in the project's history: still not in a copy."""
    (project / ".compostskills" / "checks" / "t1").mkdir(parents=True)
    (project / ".compostskills" / "checks" / "t1" / "x.txt").write_text("x\n")
    write_tasks(project, FAILING + task("t0", "test -e .compostskills/tasks.toml"))
    commit(project, {})
    return task("t0", "test -e .compostskills/tasks.toml -o -e .compostskills/checks")


def _unsaved_edit(project: Path) -> str:
    (project / "app.txt").write_text("edited\n")
    return task("t0", "grep -q edited app.txt")


def _untracked_file(project: Path) -> str:
    (project / ".env").write_text("TOKEN=1\n")
    return task("t0", "test -f .env")


def _own_start(project: Path) -> str:
    first = git(project, "rev-parse", "HEAD")
    commit(project, {"old.txt": "x\n"})
    commit(project, {"old.txt": None})
    with_old = git(project, "rev-parse", "HEAD~1")
    assert first != with_old
    return task("t0", "test -f old.txt", start=with_old[:12])


@pytest.mark.parametrize(
    ("prepare", "left_out"),
    [
        pytest.param(_passes, True, id="passes-already"),
        pytest.param(_hidden_check, True, id="its-hidden-checks-make-it-pass"),
        pytest.param(_tasks_file_saved, False, id="tasks-file-and-checks-kept-from-copy"),
        pytest.param(_unsaved_edit, False, id="unsaved-edit-left-out-of-copy"),
        pytest.param(_untracked_file, False, id="untracked-file-left-out-of-copy"),
        pytest.param(_own_start, True, id="copy-starts-at-the-tasks-version"),
    ],
)
def test_ac2_a_task_that_already_passes_is_left_out(
    made: Path, run: RunCli, tmp_path: Path, prepare: Callable[[Path], str], left_out: bool
) -> None:
    project = make_project(tmp_path)
    extra = prepare(project)
    write_tasks(project, FAILING + extra)
    lines = fit(run, project).out.splitlines()
    dropped = f"  t0: {preview.ALREADY_PASSES}"
    assert (dropped in lines) is left_out
    assert ("  t0" in lines) is not left_out
    assert "  t1" in lines


def test_ac2_every_task_left_out_is_refused(made: Path, run: RunCli, tmp_path: Path) -> None:
    project = make_project(tmp_path, task("t1", "true") + task("t2", "test -f app.txt"))
    result = fit(run, project)
    assert result.code == REFUSED
    assert result.err.splitlines() == [
        "No task is left to run:",
        f"  t1: {preview.ALREADY_PASSES}",
        f"  t2: {preview.ALREADY_PASSES}",
        "No agent ran.",
    ]
    assert result.out == ""


def test_ac2_setup_runs_before_the_check(made: Path, run: RunCli, tmp_path: Path) -> None:
    project = make_project(
        tmp_path, 'setup = "touch ready"\n' + FAILING + task("t0", "test -f ready")
    )
    assert f"  t0: {preview.ALREADY_PASSES}" in fit(run, project).out.splitlines()


def test_ac2_a_failing_setup_is_refused(made: Path, run: RunCli, tmp_path: Path) -> None:
    project = make_project(tmp_path, 'setup = "false"\n' + FAILING)
    result = fit(run, project)
    assert result.code == REFUSED
    assert "The setup command in the tasks file failed in a clean copy" in result.err
    assert result.out == ""


def test_ac2_a_check_that_runs_too_long_does_not_pass(
    made: Path, run: RunCli, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(copies, "COMMAND_SECONDS", 0.3)
    project = make_project(tmp_path, FAILING + task("t0", "sleep 5"))
    assert "  t0" in fit(run, project).out.splitlines()


# AC-3: a malformed tasks file is refused


@pytest.mark.parametrize(
    ("tasks_toml", "message"),
    [
        pytest.param(
            '[[task]]\nname = "t1"\nprompt = "p"\n', "task t1 has no check command", id="no-check"
        ),
        pytest.param(
            task("t1", "true") + task("t1", "true"), "two tasks are named t1", id="same-name"
        ),
        pytest.param("[[task]\n", "The tasks file can't be read: ", id="not-toml"),
        pytest.param(b"setup = '\xff'\n", "The tasks file can't be read: ", id="not-utf8"),
        pytest.param(
            task("t1", "false", start="nowhere"),
            "task t1 starts at a version this project doesn't have",
            id="unknown-start",
        ),
        pytest.param('[[task]]\nprompt = "p"\ncheck = "c"\n', "a task has no name", id="no-name"),
        pytest.param(
            '[[task]]\nname = "t1"\ncheck = "c"\n', "task t1 has no prompt", id="no-prompt"
        ),
        pytest.param(task("../up", "false"), "'../up' can't be a task name", id="bad-name"),
        pytest.param('task = "t1"\n', "each task must be a [[task]] table", id="task-not-a-list"),
        pytest.param(
            'task = ["t1"]\n', "each task must be a [[task]] table", id="task-not-a-table"
        ),
        pytest.param('setup = "true"\n', "it holds no tasks", id="no-tasks"),
        pytest.param("setup = 3\n" + FAILING, "setup must be one command", id="setup-not-text"),
        pytest.param(
            FAILING + "start = 3\n", "task t3 has a start that isn't a version", id="start-not-text"
        ),
    ],
)
def test_ac3_a_malformed_tasks_file_is_refused(
    made: Path, run: RunCli, tmp_path: Path, tasks_toml: str | bytes, message: str
) -> None:
    project = make_project(tmp_path, tasks_toml=None)
    write_tasks(project, tasks_toml)
    result = fit(run, project)
    assert result.code == REFUSED
    assert message in result.err
    assert result.err.rstrip().endswith("Nothing ran.")
    assert result.out == ""


def test_ac3_line_of_unreadable_tasks_file_is_named(
    made: Path, run: RunCli, tmp_path: Path
) -> None:
    project = make_project(tmp_path, FAILING + "name = \n")
    assert "line 13" in fit(run, project).err


def test_a_project_with_no_saved_versions_is_refused(
    made: Path, run: RunCli, tmp_path: Path
) -> None:
    project = tmp_path / "loose"
    project.mkdir()
    write_tasks(project, FAILING)
    result = fit(run, project)
    assert result.code == REFUSED
    assert "holds no saved versions, so a fit test can't make clean copies of it" in result.err


def test_a_fit_test_without_git_is_refused(made: Path, run: RunCli, tmp_path: Path) -> None:
    project = make_project(tmp_path)
    result = run("fit", "myx", "--project", str(project), env={"PATH": ""})
    assert result.code == REFUSED
    assert "A fit test needs git to copy the project, and git is not installed." in result.err


def test_a_version_whose_files_cannot_be_read_is_refused(tmp_path: Path) -> None:
    project = make_project(tmp_path)
    with pytest.raises(Refusal, match="could not be read"):
        copies.fresh_copy(os.environ, project, "0" * 40).__enter__()


def test_a_link_leading_out_of_the_project_is_refused(
    made: Path, run: RunCli, tmp_path: Path
) -> None:
    project = make_project(tmp_path)
    (project / "config").symlink_to("/etc/hostname")
    commit(project, {})
    result = fit(run, project)
    assert result.code == REFUSED
    assert f"A clean copy of {project} can't be made: config is a link" in result.err


def test_reading_the_project_too_long_is_refused(
    made: Path, run: RunCli, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(copies, "GIT_SECONDS", 0)
    result = fit(run, make_project(tmp_path))
    assert result.code == REFUSED
    assert "saved files took more than 0 seconds" in result.err


def test_a_remix_with_no_recorded_sections_is_refused(
    made: Path, run: RunCli, tmp_path: Path, home: Path
) -> None:
    pile = home / "pile.toml"
    text = pile.read_text()
    start = text.index("[[compostskills.remix.lineage]]")
    end = text.index("[[compostskills.remix]]", start)
    pile.write_text(text[:start] + text[end:])
    result = fit(run, make_project(tmp_path))
    assert result.code == REFUSED
    assert "Remix 'myx' records no sections it came from" in result.err


def test_a_git_too_old_for_the_copy_settings_is_refused_in_plain_words(
    made: Path, run: RunCli, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An option this git doesn't know, as a git older than 2.40 says of the copy settings."""
    monkeypatch.setattr(copies, "EXACT", [*copies.EXACT, "--no-such-option"])
    result = fit(run, make_project(tmp_path))
    assert result.code == REFUSED
    assert "this git is too old, and a fit test needs git 2.40 or newer" in result.err
    assert "no-such-option" not in result.err


@pytest.mark.parametrize(
    ("said", "why"),
    [
        pytest.param(
            "fatal: detected dubious ownership in repository at '/srv/app'\n",
            "another user owns the folder",
            id="owned-by-another-user",
        ),
        pytest.param("fatal: something else\n", "check that git can read the folder", id="other"),
    ],
)
def test_other_git_failures_are_named_in_plain_words(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, said: str, why: str
) -> None:
    """git's own words never reach the person: they can hold words and full versions."""

    def refused(env: object, project: Path, *args: str) -> subprocess.CompletedProcess:
        return subprocess.CompletedProcess(["git"], 128, b"", said.encode())

    monkeypatch.setattr(copies, "_git", refused)
    with pytest.raises(Refusal) as refusal:
        copies.version_of(os.environ, tmp_path, None)
    assert why in refusal.value.message
    assert "fatal" not in refusal.value.message


def test_an_interrupted_check_stops_everything_it_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The person's Ctrl-C ends the check's whole process group, not only compostskills."""
    real_wait = subprocess.Popen.wait

    def interrupted(self: subprocess.Popen, timeout: float | None = None) -> int:
        if timeout is not None:
            raise KeyboardInterrupt
        return real_wait(self)

    monkeypatch.setattr(subprocess.Popen, "wait", interrupted)
    marker = tmp_path / "still-running"
    with pytest.raises(KeyboardInterrupt):
        copies.run_command(os.environ, tmp_path, f"(sleep 1; touch {marker}) & sleep 5")
    time.sleep(1.5)
    assert not marker.exists()


def test_checks_never_see_git_settings_that_point_at_another_repo(
    made: Path, run: RunCli, tmp_path: Path
) -> None:
    project = make_project(tmp_path, FAILING + task("t0", 'test -z \\"$GIT_DIR$GIT_WORK_TREE\\"'))
    env = {"GIT_DIR": str(project / ".git"), "GIT_WORK_TREE": str(project)}
    lines = run("fit", "myx", "--project", str(project), env=env).out.splitlines()
    assert f"  t0: {preview.ALREADY_PASSES}" in lines


def test_a_check_out_of_time_stops_everything_it_started(
    made: Path, run: RunCli, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(copies, "COMMAND_SECONDS", 0.5)
    marker = tmp_path / "still-running"
    project = make_project(tmp_path, FAILING + task("t0", f"(sleep 1.5; touch {marker}) & sleep 5"))
    assert "  t0" in fit(run, project).out.splitlines()
    time.sleep(2)
    assert not marker.exists()


def test_a_remix_whose_snapshot_has_no_record_is_refused(
    made: Path, run: RunCli, tmp_path: Path, home: Path
) -> None:
    pile = home / "pile.toml"
    doc = tomlkit.parse(pile.read_text())
    doc["compostskills"]["snapshot"] = [
        s for s in doc["compostskills"]["snapshot"] if s["skill"] != "x"
    ]
    pile.write_text(tomlkit.dumps(doc))
    result = fit(run, make_project(tmp_path))
    assert result.code == REFUSED
    assert "has no record of the snapshot of x that a remix came from" in result.err


def test_the_upstream_arm_is_the_newest_snapshot_the_remix_came_from(
    made: Path, run: RunCli, tmp_path: Path, home: Path
) -> None:
    """A remix whose sections came from two versions is tried against the newer one, even when
    most of its sections came from the older."""
    v2 = commit(made, {"skills/x/SKILL.md": SKILL_X.replace("Do it.", "Do it well.")})
    ok(run, "status")
    ok(run, "rule", "myx", "Steps", "adopt", "--note", "take it")
    ok(run, "advance", "acme/skills")
    pile = home / "pile.toml"
    doc = tomlkit.parse(pile.read_text())
    older = next(s["id"] for s in doc["compostskills"]["snapshot"] if s["skill"] == "x")
    myx = next(r for r in doc["compostskills"]["remix"] if r["name"] == "myx")
    for origin in myx["lineage"][1:]:
        origin["snapshot"] = older
    pile.write_text(tomlkit.dumps(doc))
    lines = fit(run, make_project(tmp_path)).out.splitlines()
    assert f"  upstream x, version {v2[:12]}" in lines


def test_an_unknown_target_is_refused(made: Path, run: RunCli, tmp_path: Path) -> None:
    result = fit(run, make_project(tmp_path), target="nothing-here")
    assert result.code == REFUSED
    assert "No remix or skill named 'nothing-here'." in result.err


# AC-4: the preview comes first


def test_ac4_the_preview_comes_first(made: Path, run: RunCli, tmp_path: Path) -> None:
    project = make_project(tmp_path)
    result = fit(run, project)
    assert result.code == REFUSED
    assert result.out.splitlines() == [
        f"Fit test of myx on {project}",
        "",
        "Arms, each running every task 2 times:",
        "  no skill",
        f"  upstream x, version {v(made)[:12]}",
        "  your remix myx",
        "Tasks:",
        "  t1",
        "  t2",
        "  t3",
        "This skill holds code the agent may run:",
        "  run.sh",
        "",
        "18 runs in all. Spending stops at $5.00.",
        "Start these 18 runs? [y/N] ",
        "No runs started.",
    ]
    assert result.err == ""


@pytest.mark.parametrize(
    ("target", "arms", "runs"),
    [
        pytest.param("x", ["  no skill", "  upstream x, version {v}"], 12, id="skill"),
        pytest.param(
            "mylocal",
            ["  no skill", "  upstream local, as brought in from pack", "  your remix mylocal"],
            18,
            id="remix-of-a-local-folder",
        ),
    ],
)
def test_ac4_arms_follow_the_target(
    made: Path, run: RunCli, tmp_path: Path, target: str, arms: list[str], runs: int
) -> None:
    lines = fit(run, make_project(tmp_path), target=target).out.splitlines()
    start = lines.index("Arms, each running every task 2 times:") + 1
    assert lines[start : lines.index("Tasks:")] == [a.format(v=v(made)[:12]) for a in arms]
    assert f"{runs} runs in all. Spending stops at $5.00." in lines


def test_ac4_the_ceiling_can_be_set(made: Path, run: RunCli, tmp_path: Path) -> None:
    lines = fit(run, make_project(tmp_path), "--ceiling", "2.5").out.splitlines()
    assert "18 runs in all. Spending stops at $2.50." in lines


@pytest.mark.parametrize("ceiling", ["0", "-1", "lots", "inf", "nan", "0.001"])
def test_ac4_a_ceiling_that_is_no_amount_is_refused(
    made: Path, run: RunCli, tmp_path: Path, ceiling: str
) -> None:
    result = fit(run, make_project(tmp_path), f"--ceiling={ceiling}")
    assert result.code == REFUSED
    assert f"'{ceiling}' isn't an amount of dollars, a cent or more" in result.err
    assert result.out == ""


# AC-5: code in the skill is named in the preview


def test_ac5_code_in_the_skill_is_named(run: RunCli, tmp_path: Path) -> None:
    kit = make_skill(tmp_path / "pack", "kit", "# Steps\nUse the tools.\n")
    (kit / "scripts").mkdir()
    (kit / "scripts" / "notes.txt").write_text("read me\n")
    (kit / "helper.py").write_text("print(1)\n")
    (kit / "build.sh").write_text("echo hi\n")
    (kit / "plain.md").write_text("words\n")
    (kit / "tool").write_text("#!/bin/sh\n")
    (kit / "tool").chmod(0o755)
    ok(run, "add", "--path", str(tmp_path / "pack"))
    lines = fit(run, make_project(tmp_path), target="kit").out.splitlines()
    start = lines.index("This skill holds code the agent may run:") + 1
    assert lines[start : start + 5] == [
        "  build.sh",
        "  helper.py",
        "  scripts/notes.txt",
        "  tool",
        "",
    ]


# AC-6: declining runs nothing


@pytest.mark.parametrize("answer", ["n\n", "no\n", "\n", ""])
def test_ac6_declining_runs_nothing(
    made: Path, run: RunCli, tmp_path: Path, home: Path, answer: str
) -> None:
    project = make_project(tmp_path)
    before = tree_state(home)
    result = fit(run, project, answer=answer)
    assert result.code == REFUSED
    assert result.out.endswith("No runs started.\n")
    assert result.err == ""
    assert tree_state(home) == before


# AC-7: confirming without a prompt


def test_ac7_yes_skips_the_question(made: Path, run: RunCli, tmp_path: Path) -> None:
    result = fit(run, make_project(tmp_path), "--yes")
    assert "Start these" not in result.out
    assert result.out.splitlines()[-1] == "18 runs in all. Spending stops at $5.00."
    assert NOT_BUILT in result.err
    assert result.code == REFUSED


@pytest.mark.parametrize("answer", ["y\n", "YES\n"])
def test_ac7_a_yes_goes_on_to_the_runs(
    made: Path, run: RunCli, tmp_path: Path, answer: str
) -> None:
    result = fit(run, make_project(tmp_path), answer=answer)
    assert NOT_BUILT in result.err
    assert "No runs started." not in result.out


def test_section_mode_is_refused_until_it_is_built(made: Path, run: RunCli, tmp_path: Path) -> None:
    result = fit(run, make_project(tmp_path), "--sections")
    assert result.code == REFUSED
    assert "Section mode isn't built yet." in result.err


def test_checks_run_in_a_copy_and_leave_the_project_as_it_was(
    made: Path, run: RunCli, tmp_path: Path
) -> None:
    """The safety fact: a person's checks and setup run only in throwaway copies."""
    project = make_project(
        tmp_path, 'setup = "touch set-up"\n' + task("t1", "touch touched; false")
    )
    (project / ".env").write_text("TOKEN=1\n")
    before = tree_state(project)
    assert fit(run, project).code == REFUSED
    assert tree_state(project) == before
