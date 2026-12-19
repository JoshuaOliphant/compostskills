"""A fit test compares the remix with upstream, keeps its report, and lineage names the last one
(OLI-533 AC-12 and AC-16, built in OLI-537). Every run goes through the fake `claude`."""

import re
from datetime import datetime, tzinfo
from pathlib import Path

import pytest

from compostskills.errors import OK, Refusal
from compostskills.fit import record
from compostskills.manifest import Manifest
from tests.conftest import RunCli
from tests.test_fit import make_project
from tests.test_fit_run import THREE, Fake, fake, go, made, one_task, remix_marked, report  # noqa: F401

__all__ = ["fake", "made", "remix_marked"]  # fixtures, imported so pytest finds them


# AC-12: the remix is compared with upstream too


def test_ac12_the_report_weighs_the_remix_against_upstream(
    remix_marked: Path, run: RunCli, tmp_path: Path, fake: Fake
) -> None:
    result = go(
        run, make_project(tmp_path, THREE), fake, none=["fail"], upstream=["fail"], remix=["pass"]
    )
    text = report(result)
    assert "your remix myx against upstream: helps" in text
    assert re.search(r"your remix myx: (\d) of \1 runs passed", text)  # every run it took


def test_ac12_upstream_keeps_running_while_the_remix_still_needs_it(
    remix_marked: Path, run: RunCli, tmp_path: Path, fake: Fake
) -> None:
    # Upstream against no skill settles as helping at its fourth run, but the remix against
    # upstream doesn't, so upstream's runs go on past it.
    go(run, make_project(tmp_path, THREE), fake, none=["fail"], upstream=["pass"], remix=["pass"])
    assert [c["key"] for c in fake.calls()].count("upstream") >= 5


def test_ac12_a_skill_with_no_remix_has_no_such_line(
    made: Path, run: RunCli, tmp_path: Path, fake: Fake
) -> None:
    result = go(run, one_task(tmp_path), fake, target="x")
    assert "against upstream" not in report(result)


# AC-16: the report is kept, and lineage names the last fit test


class _OneSecond:
    """A clock stuck in one second, so two fit tests are saved in the same second."""

    @staticmethod
    def now(tz: tzinfo | None = None) -> datetime:
        return datetime(2026, 12, 19, 23, 40, 0, tzinfo=tz)


def test_ac16_the_report_is_kept_and_lineage_names_the_last_fit_test(
    remix_marked: Path,
    run: RunCli,
    tmp_path: Path,
    fake: Fake,
    home: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(record, "datetime", _OneSecond)
    project = make_project(tmp_path, THREE)
    go(run, project, fake, none=["fail"], upstream=["pass"], remix=["fail"])
    second = go(run, project, fake, none=["fail"], upstream=["fail"], remix=["pass"])
    assert second.code == OK
    kept = sorted((home / "fits").iterdir())
    names = ["2026-12-19-234000-myx-2.txt", "2026-12-19-234000-myx.txt"]
    assert [p.name for p in kept] == names  # both kept, though saved in one second
    kept = [kept[1], kept[0]]  # the first, then the second
    assert kept[-1].read_text().startswith("Fit report: myx on ")
    assert f"The full report is kept at {kept[-1]}." in second.out

    lines = run("lineage", "myx").out.splitlines()
    m = Manifest.load(home / "pile.toml")
    last = record.last_for(m, "myx")
    assert last is not None and last.report_path == str(kept[-1])
    sid = last.snapshot_ids[0]
    assert lines[-1] == (
        f"Last fit test, {last.date}, of upstream snapshot {sid}: "
        "upstream against no skill: too close to call; "
        "your remix against no skill: helps; your remix against upstream: helps"
    )
    assert last.project == str(project) and last.tasks_content_id


def test_ac16_a_fit_test_stopped_at_the_ceiling_is_kept_too(
    remix_marked: Path, run: RunCli, tmp_path: Path, fake: Fake, home: Path
) -> None:
    go(run, make_project(tmp_path, THREE), fake, "--ceiling", "0.15")
    last = record.last_for(Manifest.load(home / "pile.toml"), "myx")
    assert last is not None and set(last.verdicts.values()) == {"not enough runs"}


def test_ac16_a_fit_test_that_couldnt_sign_in_keeps_nothing(
    remix_marked: Path, run: RunCli, tmp_path: Path, fake: Fake, home: Path
) -> None:
    go(run, one_task(tmp_path), fake, none=["signed-out"])
    assert not (home / "fits").exists()
    assert run("lineage", "myx").out.splitlines()[-1].startswith("  ")  # no fit line


def test_ac16_a_skill_tested_without_a_remix_is_kept_without_one(
    made: Path, run: RunCli, tmp_path: Path, fake: Fake, home: Path
) -> None:
    go(run, one_task(tmp_path), fake, "--json", target="x")
    items = Manifest.load(home / "pile.toml").items(record.TABLE)
    assert len(items) == 1 and "remix" not in items[0]
    assert record.last_for(Manifest.load(home / "pile.toml"), "x") is None


def test_a_hand_edited_fit_record_missing_a_key_is_refused(home: Path, tmp_path: Path) -> None:
    m = Manifest.load(tmp_path / "pile.toml")
    m.append(record.TABLE, {"remix": "myx", "date": "2026-12-19"})
    with pytest.raises(Refusal) as refused:
        record.last_for(m, "myx")
    assert "'compostskills.fit' entry with no 'project'" in refused.value.message
