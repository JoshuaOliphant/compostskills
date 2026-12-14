"""Snapshot records: which snapshot holds which skill from which source, as
`[[compostskills.snapshot]]`, in the order they were taken."""

from dataclasses import asdict, dataclass

from compostskills.manifest import Manifest
from compostskills.store import SnapshotId

TABLE = "snapshot"


@dataclass(frozen=True)
class SnapshotRecord:
    id: SnapshotId
    source: str
    skill: str
    path: str
    version: str | None


def _from(item: dict) -> SnapshotRecord:
    return SnapshotRecord(
        id=SnapshotId(item["id"]),
        source=item["source"],
        skill=item["skill"],
        path=item["path"],
        version=item.get("version"),
    )


def record(m: Manifest, r: SnapshotRecord) -> None:
    m.append(TABLE, asdict(r))


def _all(m: Manifest) -> list[SnapshotRecord]:
    return [_from(item) for item in m.items(TABLE)]


def for_skill(m: Manifest, skill: str) -> list[SnapshotRecord]:
    """Every snapshot of `skill`, oldest first."""
    return [r for r in _all(m) if r.skill == skill]


def for_source(m: Manifest, source: str) -> list[SnapshotRecord]:
    return [r for r in _all(m) if r.source == source]
