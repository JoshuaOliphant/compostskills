"""Snapshot records: which snapshot holds which skill from which source, as
`[[compostskills.snapshot]]`, in the order they were taken."""

from dataclasses import asdict, dataclass

from compostskills.errors import Refusal
from compostskills.manifest import Manifest, field
from compostskills.store import SnapshotId, is_snapshot_id

TABLE = "snapshot"


@dataclass(frozen=True)
class SnapshotRecord:
    id: SnapshotId
    source: str
    skill: str
    path: str
    version: str | None


def _from(m: Manifest, item: dict) -> SnapshotRecord:
    sid = field(m, TABLE, item, "id")
    if not is_snapshot_id(sid):
        raise Refusal(f"The manifest {m.path} has a snapshot record with a bad id '{sid}'.")
    return SnapshotRecord(
        id=SnapshotId(sid),
        source=field(m, TABLE, item, "source"),
        skill=field(m, TABLE, item, "skill"),
        path=field(m, TABLE, item, "path"),
        version=item.get("version"),
    )


def record(m: Manifest, r: SnapshotRecord) -> None:
    m.append(TABLE, asdict(r))


def _all(m: Manifest) -> list[SnapshotRecord]:
    return [_from(m, item) for item in m.items(TABLE)]


def for_skill(m: Manifest, skill: str) -> list[SnapshotRecord]:
    """Every snapshot of `skill`, oldest first."""
    return [r for r in _all(m) if r.skill == skill]


def for_source(m: Manifest, source: str) -> list[SnapshotRecord]:
    return [r for r in _all(m) if r.source == source]
