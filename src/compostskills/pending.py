"""Pending versions: the upstream version the last status compared each source against.

One `[[compostskills.pending]]` record per source, with the version and the snapshot of each
of its skills at that version (`[compostskills.pending.snapshots]`, skill name to snapshot id).
Rulings and advance refer to it; status replaces it each time the upstream has moved.
"""

from dataclasses import asdict, dataclass

from compostskills.errors import Refusal
from compostskills.manifest import Manifest, field
from compostskills.store import SnapshotId, is_snapshot_id

TABLE = "pending"


@dataclass(frozen=True)
class Pending:
    source: str
    version: str
    snapshots: dict[str, SnapshotId]  # skill name to its snapshot at `version`


def _from(m: Manifest, item: dict) -> Pending:
    source = field(m, TABLE, item, "source")
    found = item.get("snapshots", {})
    if not isinstance(found, dict) or not all(is_snapshot_id(v) for v in found.values()):
        raise Refusal(
            f"The manifest {m.path} has a pending version for '{source}' whose snapshots "
            "are not skill names with snapshot ids."
        )
    return Pending(
        source=source,
        version=field(m, TABLE, item, "version"),
        snapshots={str(k): SnapshotId(v) for k, v in found.items()},
    )


def _others(m: Manifest, source: str) -> list[dict]:
    return [item for item in m.items(TABLE) if field(m, TABLE, item, "source") != source]


def get(m: Manifest, source: str) -> Pending | None:
    return next(
        (_from(m, item) for item in m.items(TABLE) if field(m, TABLE, item, "source") == source),
        None,
    )


def record(m: Manifest, p: Pending) -> None:
    """Make `p` the pending version of its source, in place of any earlier one."""
    m.replace(TABLE, [*_others(m, p.source), asdict(p)])


def clear(m: Manifest, source: str) -> None:
    m.replace(TABLE, _others(m, source))
