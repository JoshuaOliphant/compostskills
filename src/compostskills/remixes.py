"""Remixes: a person's own editable version of a skill, started from a snapshot.

Each remix is a folder `<home>/remixes/<name>/` and a `[[compostskills.remix]]` record holding
its lineage: which snapshot section each of its sections came from
(`[[compostskills.remix.lineage]]`).
"""

import re
import shutil
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

from compostskills import sections, snapshots
from compostskills.errors import Refusal
from compostskills.manifest import Manifest, field
from compostskills.store import SnapshotId, Store, is_snapshot_id

TABLE = "remix"
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


@dataclass(frozen=True)
class SectionOrigin:
    key: str  # the section's key in the remix
    snapshot: SnapshotId
    source_key: str  # the section's key in that snapshot
    skill: str
    text_hash: str  # of the section's text in that snapshot


@dataclass(frozen=True)
class Remix:
    name: str
    skill: str
    source: str
    folder: Path
    origins: list[SectionOrigin]


def folder_for(home: Path, name: str) -> Path:
    return home / "remixes" / name


def _origin(m: Manifest, item: dict) -> SectionOrigin:
    table = f"{TABLE}.lineage"
    sid = field(m, table, item, "snapshot")
    if not is_snapshot_id(sid):
        raise Refusal(
            f"The manifest {m.path} has a remix section record with a bad snapshot id '{sid}'."
        )
    return SectionOrigin(
        key=field(m, table, item, "key"),
        snapshot=SnapshotId(sid),
        source_key=field(m, table, item, "source_key"),
        skill=field(m, table, item, "skill"),
        text_hash=field(m, table, item, "text_hash"),
    )


def _from(m: Manifest, home: Path, item: dict) -> Remix:
    name = field(m, TABLE, item, "name")
    origins = item.get("lineage", [])
    if not isinstance(origins, list):
        raise Refusal(f"The manifest {m.path} has remix '{name}' whose lineage is not a list.")
    return Remix(
        name=name,
        skill=field(m, TABLE, item, "skill"),
        source=field(m, TABLE, item, "source"),
        folder=folder_for(home, name),
        origins=[_origin(m, o) for o in origins],
    )


def _record(r: Remix) -> dict:
    return {
        "name": r.name,
        "skill": r.skill,
        "source": r.source,
        "lineage": [asdict(o) for o in r.origins],
    }


def all(m: Manifest, home: Path) -> list[Remix]:  # noqa: A001 - the interface names it `all`
    return [_from(m, home, item) for item in m.items(TABLE)]


def get(m: Manifest, home: Path, name: str) -> Remix:
    for remix in all(m, home):
        if remix.name == name:
            return remix
    raise Refusal(f"No remix named '{name}'.")


def save(m: Manifest, r: Remix) -> None:
    """Record `r`, in place of the remix of the same name if there is one."""
    items = m.items(TABLE)
    names = [item.get("name") for item in items]
    if r.name in names:
        items[names.index(r.name)] = _record(r)
    else:
        items.append(_record(r))
    m.replace(TABLE, items)


def create(m: Manifest, store: Store, home: Path, skill: str, name: str) -> Remix:
    """Copy the newest snapshot of `skill` into a new remix folder and record its origins.

    The record goes into `m` unsaved; the caller saves it, and removes `Remix.folder` if that
    fails.
    """
    if not _NAME.fullmatch(name):
        raise Refusal(
            f"'{name}' can't be a remix name: use letters, digits, '.', '_' and '-', "
            "starting with a letter or digit."
        )
    for existing in all(m, home):
        if existing.name == name:
            raise Refusal(
                f"A remix named '{name}' already exists (made from {existing.skill}). "
                "Choose another name. Nothing was changed."
            )
    folder = folder_for(home, name)
    if folder.exists() or folder.is_symlink():
        raise Refusal(
            f"Something is already at {folder}. Move it or choose another name. "
            "Nothing was changed."
        )
    taken = snapshots.for_skill(m, skill)
    if not taken:
        raise Refusal(f"No skill named '{skill}' has been brought in. Bring it in with 'add'.")
    newest = taken[-1]
    snapshot = store.get(newest.id, skill)
    origins = [
        SectionOrigin(s.key, newest.id, s.key, skill, sections.text_hash(s.text))
        for s in sections.split(snapshot)
    ]
    folder.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".incoming-", dir=folder.parent))
    try:
        # copytree also copies the snapshot folder's mode over mkdtemp's private one
        shutil.copytree(snapshot, staging, dirs_exist_ok=True)
        staging.rename(folder)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    remix = Remix(name, skill, newest.source, folder, origins)
    save(m, remix)
    return remix
