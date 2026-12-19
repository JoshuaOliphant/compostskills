"""What a fit test leaves behind: its full report as a file under the compostskills folder, named
by date, and a record in the manifest that `lineage` reads for the last fit test of a remix."""

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from compostskills import manifest
from compostskills.context import Context
from compostskills.fit.report import FitReport
from compostskills.manifest import Manifest

TABLE = "fit"
FOLDER = "fits"


@dataclass(frozen=True)
class FitRecord:
    date: str
    project: str
    snapshot_ids: list[str]
    remix: str | None
    tasks_content_id: str
    verdicts: dict[str, str]
    report_path: str


def save(ctx: Context, m: Manifest, report: FitReport) -> Path:
    """Keep `report` under the compostskills folder and record it in `m`; returns the file."""
    now = datetime.now(UTC)
    folder = ctx.home / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"{now:%Y-%m-%d-%H%M%S}-{report.plan.target}"
    path = folder / f"{stem}.txt"
    n = 1
    while path.exists():  # two fit tests in one second keep both reports
        n += 1
        path = folder / f"{stem}-{n}.txt"
    path.write_text(report.to_text() + "\n", encoding="utf-8")
    remix = next((a for a in report.plan.arms if a.name == "remix"), None)
    m.append(
        TABLE,
        {
            "date": now.date().isoformat(),
            "project": str(report.plan.project),
            "snapshots": [a.snapshot for a in report.plan.arms if a.snapshot],
            "remix": report.plan.target if remix else None,
            "tasks": report.plan.tasks_id,
            "verdicts": dict(report.verdicts),
            "report": str(path),
        },
    )
    m.save()
    return path


def _record(m: Manifest, item: dict[str, Any]) -> FitRecord:
    def need(key: str) -> Any:
        return manifest.field(m, TABLE, item, key)

    return FitRecord(
        date=need("date"),
        project=need("project"),
        snapshot_ids=list(need("snapshots")),
        remix=item.get("remix"),
        tasks_content_id=need("tasks"),
        verdicts=dict(need("verdicts")),
        report_path=need("report"),
    )


def last_for(m: Manifest, remix: str) -> FitRecord | None:
    """The newest fit test of `remix`, or None when it has had none."""
    found = [item for item in m.items(TABLE) if item.get("remix") == remix]
    return _record(m, found[-1]) if found else None
