"""`compostskills fit` running its arms through a fake `claude`: fresh copies, each arm's own skill,
the check deciding each run, the verdicts, the ceiling, the early stop, and the report (OLI-533
AC-8 to AC-15, built in OLI-536). Nothing here spends money."""

import io
import json
import os
import re
import subprocess
import tempfile
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import pytest

from compostskills.cli import main
from compostskills.errors import OK, PARTIAL, READER_GONE, REFUSED
from compostskills.fit import runner, schedule
from compostskills.fit.runner import RunResult
from tests.conftest import CliResult, RunCli, tree_state, unbuffered
from tests.fixtures.acme import acme
from tests.fixtures.repos import commit, git
from tests.test_fit import make_project, task, write_tasks

FAKE = Path(__file__).parent / "fixtures" / "fit" / "fake_claude"
SIGNED_OUT_STREAM = Path(__file__).parent / "fixtures" / "fit" / "signed_out.jsonl"
SOLVED = "test -f solved"
THREE = "".join(task(f"t{n}", SOLVED) for n in (1, 2, 3))


@dataclass
class Fake:
    root: Path

    def env(self, **steps: list[str]) -> dict[str, str]:
        plan = self.root / "plan.json"
        plan.write_text(
            json.dumps({"none": ["fail"], "upstream": ["fail"], "remix": ["fail"]} | steps)
        )
        return {
            "PATH": f"{FAKE}:{os.environ['PATH']}",
            "FAKE_FIT_PLAN": str(plan),
            "FAKE_FIT_LOG": str(self.root / "log.jsonl"),
        }

    def calls(self) -> list[dict[str, Any]]:
        log = self.root / "log.jsonl"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


@pytest.fixture
def fake(tmp_path: Path) -> Fake:
    root = tmp_path / "fake"
    root.mkdir()
    return Fake(root)


@pytest.fixture
def made(upstreams: Path, run: RunCli, tmp_path: Path) -> Path:
    """acme/skills brought in, with remix `myx` of skill `x`."""
    return acme(upstreams, run, tmp_path)


@pytest.fixture
def remix_marked(made: Path, home: Path) -> Path:
    """The remix myx, marked so the fake `claude` knows it from upstream x."""
    skill_md = home / "remixes" / "myx" / "SKILL.md"
    skill_md.write_text(skill_md.read_text() + "\nfake-arm: remix\n")
    return made


def go(run: RunCli, project: Path, fake: Fake, *more: str, target: str = "myx", **steps: list[str]):
    return run("fit", target, "--project", str(project), "--yes", *more, env=fake.env(**steps))


def one_task(tmp_path: Path, check: str = SOLVED) -> Path:
    return make_project(tmp_path, task("t1", check))


def report(result: CliResult) -> str:
    return result.out[result.out.index("Fit report:") :]


# AC-7: confirming without a prompt


def test_ac7_yes_skips_the_question_and_starts_the_runs(
    remix_marked: Path, run: RunCli, tmp_path: Path, fake: Fake
) -> None:
    result = go(run, make_project(tmp_path, THREE), fake)
    assert "Start these" not in result.out
    assert "18 runs in all. Spending stops at $5.00.\nFit report: myx" in result.out
    assert fake.calls()


@pytest.mark.parametrize("answer", ["y\n", "YES\n"])
def test_ac7_a_yes_goes_on_to_the_runs(
    remix_marked: Path, run: RunCli, tmp_path: Path, fake: Fake, answer: str
) -> None:
    project = make_project(tmp_path, THREE)
    result = run("fit", "myx", "--project", str(project), env=fake.env(), answer=answer)
    assert "No runs started." not in result.out
    assert "Fit report: myx" in result.out
    assert fake.calls()


# AC-8: every run gets a fresh copy of the committed project


def test_ac8_each_run_works_in_a_clean_copy_and_leaves_the_project_alone(
    remix_marked: Path, run: RunCli, tmp_path: Path, fake: Fake
) -> None:
    project = make_project(tmp_path, task("t1", "test -f solved && test -f judge.txt"))
    (project / ".compostskills" / "checks" / "t1").mkdir(parents=True)
    (project / ".compostskills" / "checks" / "t1" / "judge.txt").write_text("checks\n")
    (project / "app.txt").write_text("an edit not saved\n")
    (project / ".env").write_text("TOKEN=1\n")
    before = tree_state(project)
    result = go(run, project, fake, none=["pass"], upstream=["pass"], remix=["pass"])
    assert result.code == OK, result.err
    calls = fake.calls()
    assert len(calls) == 3  # after one round each, a second couldn't change any verdict
    for call in calls:
        assert call["files"] == ["app.txt"]
        assert call["texts"]["app.txt"] == "v1\n"  # the saved version, not the edit
        assert (Path(call["cwd"]) / "app.txt").exists() is False  # the copy is gone
        assert not Path(call["config"]).exists() and not Path(call["home"]).exists()
    assert "  t1: 1 of 1" in report(result)  # judge.txt came in after the agent, so t1 passed
    assert tree_state(project) == before


def test_ac8_a_copy_holds_the_files_at_the_tasks_start_version(
    remix_marked: Path, run: RunCli, tmp_path: Path, fake: Fake
) -> None:
    project = make_project(tmp_path, tasks_toml=None)
    first = git(project, "rev-parse", "HEAD")
    commit(project, {"later.txt": "later\n"})
    write_tasks(project, task("t1", SOLVED, start=first))
    go(run, project, fake)
    assert {tuple(c["files"]) for c in fake.calls()} == {("app.txt",)}


# AC-9: each arm sees only its own version of the skill


def test_ac9_each_arm_gets_its_own_skill_and_nothing_personal(
    remix_marked: Path, run: RunCli, tmp_path: Path, fake: Fake, user_home: Path
) -> None:
    project = make_project(tmp_path, tasks_toml=None)
    commit(
        project,
        {
            ".claude/skills/myx/SKILL.md": "a copy of the remix\n",
            ".claude/skills/x/SKILL.md": "a copy of x\n",
            ".claude/skills/other/SKILL.md": "the project's own\n",
        },
    )
    write_tasks(project, task("t1", SOLVED))
    (user_home / ".claude" / "skills" / "mine").mkdir(parents=True)
    (user_home / ".claude" / ".credentials.json").write_text('{"login": "kept"}')
    go(run, project, fake)
    by_key = {c["key"]: c for c in fake.calls()}
    assert set(by_key) == {"none", "upstream", "remix"}
    assert by_key["none"]["skill_files"] is None
    assert not any(a.startswith("--plugin-dir") for a in by_key["none"]["argv"])
    assert by_key["upstream"]["skill_files"] == ["SKILL.md", "notes.txt", "run.sh"]
    assert "fake-arm: remix" not in json.dumps(by_key["upstream"])
    assert by_key["remix"]["skill_files"] == ["SKILL.md", "notes.txt", "run.sh"]
    for call in fake.calls():
        assert call["files"] == [".claude/skills/other/SKILL.md", "app.txt"]
        assert call["home"] != str(user_home) and call["config"] != str(user_home / ".claude")
        assert call["credentials"] == '{"login": "kept"}'
        assert "--setting-sources=user" in call["argv"]
        assert "--strict-mcp-config" in call["argv"]
        assert f"--tools={runner.TOOLS}" in call["argv"]
        assert call["settings"]["sandbox"]["failIfUnavailable"] is True
        assert call["settings"]["sandbox"]["network"]["allowedDomains"] == []
        shell = call["settings"]["sandbox"]["filesystem"]
        private = {str(user_home / ".claude"), str(user_home / ".ssh"), str(project)}
        assert private <= set(shell["denyRead"])
        assert str(Path(call["config"])) in shell["denyRead"]  # the copied sign-in too
        assert str(user_home) not in shell["denyRead"]  # toolchains under home still run
        assert call["cwd"] in shell["allowRead"] and call["cwd"] in shell["allowWrite"]
        assert call["prompt"] == "Do t1."


def test_ac9_a_temp_folder_reached_through_a_link_still_takes_the_agents_edits(
    remix_marked: Path,
    run: RunCli,
    tmp_path: Path,
    fake: Fake,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """As a Mac's is: Claude Code matches its rules against the folder's real address."""
    (tmp_path / "real").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "real")
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "link"))
    go(run, one_task(tmp_path), fake)
    real = str((tmp_path / "real").resolve())
    for call in fake.calls():
        assert call["cwd"].startswith(real)
        assert f"Edit(/{call['cwd']}/**)" in call["settings"]["permissions"]["allow"]
        assert f"Write(/{call['cwd']}/**)" in call["settings"]["permissions"]["allow"]
        written = call["settings"]["sandbox"]["filesystem"]["allowWrite"]
        assert all(folder.startswith(real) for folder in written)
    assert fake.calls()


def test_ac9_the_arms_skill_goes_by_the_upstream_name_in_every_arm(
    remix_marked: Path, run: RunCli, tmp_path: Path, fake: Fake
) -> None:
    go(run, one_task(tmp_path), fake)
    named = [c["plugin_name"] for c in fake.calls() if c["key"] != "none"]
    assert named == [
        "x",
        "x",
    ]  # upstream and remix alike: the remix doesn't give itself away by its name


# AC-10: the check command decides each run


def test_ac10_the_check_decides_and_a_model_error_is_run_once_more(
    remix_marked: Path, run: RunCli, tmp_path: Path, fake: Fake
) -> None:
    result = go(
        run, one_task(tmp_path), fake,
        none=["fail"], upstream=["error", "pass", "error", "error"], remix=["pass"],
    )  # fmt: skip
    text = report(result)
    assert "upstream x, version" in text
    assert [c["key"] for c in fake.calls()].count("upstream") == 4
    assert "  t1: 1 of 2 (1 stopped on an error)" in text
    assert "Stopped on an error, counted as neither a pass nor a fail:" in text
    assert "the model service returned an error" in text


def test_ac10a_a_failed_sign_in_stops_every_run(
    remix_marked: Path, run: RunCli, tmp_path: Path, fake: Fake
) -> None:
    result = go(run, make_project(tmp_path), fake, none=["signed-out"])
    assert result.code == REFUSED
    assert len(fake.calls()) == 1
    text = report(result)
    assert "Stopped early: the agent couldn't sign in, so no run could work." in text
    assert text.count("the agent couldn't sign in, so no run could work") == 19
    assert "Spent $0.00 of the $5.00 ceiling." in text


def test_ac10a_the_real_sign_in_failure_is_read_as_one(tmp_path: Path) -> None:
    """The stream is trimmed from a real Claude Code 2.1.353 run that couldn't sign in (the
    OLI-534 probe). That probe ran with its own flags, so the tools and skills the stream lists
    say nothing about this runner's limits."""
    agent = runner._read(SIGNED_OUT_STREAM, None)
    assert agent.signed_out and agent.cost_usd == 0.0 and agent.model == "example-model"


def test_no_claude_installed_is_refused_before_any_run(
    remix_marked: Path, run: RunCli, tmp_path: Path, fake: Fake
) -> None:
    result = run(
        "fit", "myx", "--project", str(one_task(tmp_path)), "--yes",
        env=fake.env() | {"PATH": "/usr/bin:/bin"},
    )  # fmt: skip
    assert result.code == REFUSED
    assert "the claude command isn't installed" in result.err


# AC-11 and AC-14a: verdicts, and runs left out once a verdict is settled


def test_ac11_verdicts_against_no_skill(
    remix_marked: Path, run: RunCli, tmp_path: Path, fake: Fake
) -> None:
    result = go(
        run, make_project(tmp_path, THREE), fake, none=["fail"], upstream=["pass"], remix=["fail"]
    )
    text = report(result)
    assert "upstream x, version" in text
    # Upstream is settled as helping after 4 runs, the remix as too close to call after 5:
    # 14 of 18 runs.
    assert len(fake.calls()) == 14
    assert "4 of 4 runs passed, $0.40, 0s. Against no skill: helps" in text
    assert "your remix myx: 0 of 5 runs passed, $0.50, 0s. Against no skill: too close" in text
    assert "with 2 runs per task it catches only large differences" in text


def test_ac14a_runs_stop_once_every_verdict_is_settled(
    made: Path, run: RunCli, tmp_path: Path, fake: Fake
) -> None:
    result = go(
        run, make_project(tmp_path, THREE), fake, target="x", none=["pass"], upstream=["fail"]
    )
    assert result.code == OK
    assert len(fake.calls()) == 8  # of 12: the last two tasks' second round can't change it
    text = report(result)
    assert ". Against no skill: hurts" in text
    assert text.count("the verdict was already settled") == 4


# AC-13: cost and time per arm


def test_ac13_a_run_that_reports_no_cost_is_named_and_counted_as_all_it_could_spend(
    remix_marked: Path, run: RunCli, tmp_path: Path, fake: Fake
) -> None:
    result = go(run, one_task(tmp_path), fake, upstream=["pass@none"])
    assert result.code == PARTIAL
    text = report(result)
    assert "1 of 1 runs passed, $0.00 and 1 of unknown cost, 0s." in text
    assert "Cost unknown (a try reported none, so the totals leave it out):" in text
    assert ", t1, run 1\n" in text
    assert "Spent $0.10 of the $5.00 ceiling, not counting 1 run of unknown cost." in text
    assert "Stopped early: the cost ceiling was reached, counting a run that reported" in text
    assert len(fake.calls()) == 2  # no skill, then upstream; the remix never started


def test_ac13_a_retried_run_keeps_the_cost_and_time_of_both_tries(
    remix_marked: Path, run: RunCli, tmp_path: Path, fake: Fake
) -> None:
    result = go(run, one_task(tmp_path), fake, "--json", upstream=["error@0.30", "pass@0.25"])
    upstream = [r for r in json.loads(result.out)["runs"] if r["arm"] == "upstream"]
    assert upstream[0]["result"] == "pass" and upstream[0]["cost_usd"] == 0.55


# AC-14: spending stops at the ceiling


def test_ac14_spending_stops_at_the_ceiling(
    remix_marked: Path, run: RunCli, tmp_path: Path, fake: Fake
) -> None:
    result = go(run, make_project(tmp_path, THREE), fake, "--ceiling", "1", none=["fail@0.51"])
    assert result.code == PARTIAL
    # $0.51 + $0.10 + $0.10 for t1's round, then $0.51 for no skill on t2: $1.22.
    assert len(fake.calls()) == 4
    text = report(result)
    assert "Stopped early: the cost ceiling was reached." in text
    assert text.count("the cost ceiling was reached") == 15
    assert "Against no skill: not enough runs" in text
    assert "Spent $1.22 of the $1.00 ceiling." in text
    assert "--max-budget-usd=0.49" in fake.calls()[1]["argv"]


def test_ac14_a_retry_does_not_start_once_the_ceiling_is_spent(
    remix_marked: Path, run: RunCli, tmp_path: Path, fake: Fake
) -> None:
    result = go(run, one_task(tmp_path), fake, "--ceiling", "1", none=["error@1.02"])
    assert result.code == PARTIAL
    assert len(fake.calls()) == 1


def test_a_run_stopped_by_its_spending_cap_is_an_error_not_a_fail(
    remix_marked: Path, run: RunCli, tmp_path: Path, fake: Fake
) -> None:
    result = go(run, one_task(tmp_path), fake, upstream=["budget@0.40"])
    text = report(result)
    assert "the run used what was left of the ceiling" in text
    keys = [c["key"] for c in fake.calls()]
    assert keys[:3] == ["none", "upstream", "remix"]  # the capped run wasn't tried again


def test_ac11_an_arm_whose_runs_all_err_gets_no_verdict(
    remix_marked: Path, run: RunCli, tmp_path: Path, fake: Fake
) -> None:
    result = go(run, one_task(tmp_path), fake, none=["pass"], upstream=["error"])
    text = report(result)
    assert "  t1: 0 of 2 (2 stopped on an error)" in text  # each run tried twice
    assert "Against no skill: not enough runs" in text  # errors are neither passes nor fails


# AC-15: machine-readable report


def test_ac15_json_holds_every_run_and_nothing_else(
    remix_marked: Path, run: RunCli, tmp_path: Path, fake: Fake
) -> None:
    result = go(run, one_task(tmp_path), fake, "--json", upstream=["pass"])
    data = json.loads(result.out)
    assert [(r["arm"], r["task"], r["repeat"], r["result"]) for r in data["runs"]] == [
        ("none", "t1", 1, "fail"), ("upstream", "t1", 1, "pass"), ("remix", "t1", 1, "fail"),
        ("none", "t1", 2, "fail"), ("upstream", "t1", 2, "pass"), ("remix", "t1", 2, "fail"),
    ]  # fmt: skip
    assert all(r["cost_usd"] == 0.1 for r in data["runs"])
    assert data["verdicts"] == {
        "upstream": "helps",
        "remix": "too close to call",
        "remix against upstream": "hurts",  # why the remix's second run still ran
    }
    assert data["model"] == "example-model"
    assert "Fit test of myx" in result.err


@pytest.mark.parametrize(
    ("closed", "more", "runs", "stopped"),
    [
        ("stdout", ["--json"], 3, []),  # all it needs to settle one task
        ("stderr", [], 1, ["nobody was reading its progress any more"]),
        ("stderr", ["--ceiling", "0.05"], 1, ["the cost ceiling was reached"]),
    ],
    ids=["the report", "the progress", "the progress, at the ceiling"],
)
def test_a_reader_who_leaves_loses_no_run_already_paid_for(
    remix_marked: Path, run: RunCli, home: Path, tmp_path: Path, fake: Fake,
    closed_pipe: io.TextIOWrapper, closed: str, more: list[str], runs: int,
    stopped: list[str],
) -> None:  # fmt: skip
    """OLI-689: after `fit | head` the report is kept, and no more runs start unseen."""
    closed_pipe.reconfigure(line_buffering=True)  # so it breaks at once, as under a long report
    argv = ["fit", "myx", "--project", str(one_task(tmp_path)), "--yes", *more]
    env = {"HOME": str(tmp_path), "COMPOSTSKILLS_HOME": str(home)} | fake.env()
    out = closed_pipe if closed == "stdout" else io.StringIO()
    err = unbuffered(closed_pipe) if closed == "stderr" else io.StringIO()

    assert main(argv, env=env, stdout=out, stderr=err) == READER_GONE

    assert len(fake.calls()) == runs
    assert json.loads(run("lineage", "myx", "--json").out)["last_fit"] is not None
    [kept] = (home / "fits").iterdir()
    assert re.findall(r"Stopped early: (.*)\.", kept.read_text()) == stopped


def test_a_failed_sign_in_nobody_read_of_exits_as_unread(
    remix_marked: Path, home: Path, tmp_path: Path, fake: Fake, closed_pipe: io.TextIOWrapper
) -> None:
    """OLI-689: the exit code is the same as when Python holds text back."""
    argv = ["fit", "myx", "--project", str(one_task(tmp_path)), "--yes"]
    env = {"HOME": str(tmp_path), "COMPOSTSKILLS_HOME": str(home)} | fake.env(none=["signed-out"])

    assert main(argv, env=env, stdout=io.StringIO(), stderr=unbuffered(closed_pipe)) == READER_GONE

    assert not (home / "fits").exists()


def test_ac15_with_json_the_question_goes_to_stderr(
    remix_marked: Path, run: RunCli, tmp_path: Path, fake: Fake
) -> None:
    project = one_task(tmp_path)
    result = run("fit", "myx", "--project", str(project), "--json", env=fake.env(), answer="y\n")
    assert json.loads(result.out)["target"] == "myx"
    assert "Start these 6 runs? [y/N]" in result.err


def test_a_run_that_takes_too_long_is_stopped_and_counted_as_an_error(
    remix_marked: Path, run: RunCli, tmp_path: Path, fake: Fake, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "AGENT_SECONDS", 1)
    result = go(run, one_task(tmp_path), fake, upstream=["hang"])
    assert "  t1: 0 of 1 (1 stopped on an error)" in report(result)
    assert "the agent took longer than 1 seconds" in report(result)
    assert [c["key"] for c in fake.calls()].count("upstream") == 1  # not tried again


def test_a_run_reads_the_skill_files_the_agent_opened_and_skips_what_it_cant_read(
    tmp_path: Path,
) -> None:
    skill = tmp_path / "skill"
    stream = tmp_path / "stream.jsonl"
    opened = {"type": "tool_use", "name": "Read", "input": {"file_path": str(skill / "SKILL.md")}}
    lines = [
        "not json",
        "[1, 2]",
        json.dumps({"type": "system", "subtype": "init", "model": 3}),
        json.dumps({"type": "system", "subtype": "status"}),
        json.dumps({"type": "assistant", "message": {"content": "text, not blocks"}}),
        json.dumps({"type": "assistant", "message": {"content": ["text", opened, opened]}}),
        json.dumps(
            {
                "type": "assistant",
                "message": {
                    "content": [
                        {"type": "tool_use", "name": "Read", "input": {"file_path": "/etc/x"}},
                        {"type": "tool_use", "name": "Glob", "input": {"pattern": "*"}},
                    ]
                },
            }
        ),
        json.dumps({"type": "result", "is_error": False, "total_cost_usd": True}),
    ]
    stream.write_text("\n".join(lines) + "\n")
    agent = runner._read(stream, skill)
    assert agent.files_read == ["SKILL.md"]
    assert agent.model is None and agent.cost_usd is None and agent.finished


def test_an_interrupted_run_stops_the_agent_and_everything_it_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_wait = subprocess.Popen.wait

    def interrupted(self: subprocess.Popen, timeout: float | None = None) -> int:
        if timeout is not None:
            raise KeyboardInterrupt
        return real_wait(self)

    monkeypatch.setattr(subprocess.Popen, "wait", interrupted)
    marker = tmp_path / "still-running"
    prompt = tmp_path / "prompt.txt"
    prompt.write_text("")
    argv = ["sh", "-c", f"(sleep 1; touch {marker}) & sleep 5"]
    with pytest.raises(KeyboardInterrupt):
        runner._start(argv, tmp_path, dict(os.environ), prompt, tmp_path / "out", 30)
    time.sleep(1.5)
    assert not marker.exists()


def test_a_setup_that_fails_in_a_run_records_an_error(
    remix_marked: Path, run: RunCli, tmp_path: Path, fake: Fake
) -> None:
    once = tmp_path / "once"  # the preview's clean copy makes it; every run's setup then fails
    project = make_project(tmp_path, f'setup = "mkdir {once}"\n' + task("t1", SOLVED))
    result = go(run, project, fake)
    assert fake.calls() == []
    assert "no skill, t1, run 1: the setup failed" in report(result)


def test_a_copy_of_the_skill_kept_as_a_file_is_taken_out_too(
    remix_marked: Path, run: RunCli, tmp_path: Path, fake: Fake
) -> None:
    project = make_project(tmp_path, tasks_toml=None)
    commit(project, {".agents/skills/x": "a copy of x as one file\n"})
    write_tasks(project, task("t1", SOLVED))
    go(run, project, fake)
    assert {tuple(c["files"]) for c in fake.calls()} == {("app.txt",)}


def test_whatever_the_agent_left_running_is_stopped_when_it_finishes(
    remix_marked: Path, run: RunCli, tmp_path: Path, fake: Fake
) -> None:
    go(run, one_task(tmp_path), fake, upstream=["linger"])
    time.sleep(1.5)
    assert not Path(str(fake.root / "log.jsonl") + ".lingered").exists()


def test_a_retried_run_adds_both_tries_time_and_keeps_a_cost_either_reported() -> None:
    first = RunResult("upstream", "t1", 1, "error", None, 1.2, retry=True)
    second = RunResult("upstream", "t1", 1, "pass", 0.25, 0.5)
    merged = schedule._merged(first, second)
    assert (merged.outcome, merged.cost_usd, merged.seconds) == ("pass", 0.25, 1.7)
    neither = schedule._merged(first, replace(second, cost_usd=None))
    assert neither.cost_usd is None


def test_a_sign_in_failure_on_the_retry_keeps_the_first_tries_cost(
    remix_marked: Path, run: RunCli, tmp_path: Path, fake: Fake
) -> None:
    result = go(run, one_task(tmp_path), fake, "--json", none=["error@0.30", "signed-out"])
    runs = json.loads(result.out)["runs"]
    assert runs[0]["cost_usd"] == 0.3 and runs[0]["why"].startswith("the agent couldn't sign in")
