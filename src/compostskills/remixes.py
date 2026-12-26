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
from compostskills.files import INCOMING, write_new
from compostskills.manifest import Manifest, field
from compostskills.store import SnapshotId, Store, is_snapshot_id
from compostskills.store import files as store_files
from compostskills.store import read as store_read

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
    mine: bool = False  # whether the person says they wrote the skill, for its plant


def folder_for(home: Path, name: str) -> Path:
    return home / "remixes" / name


def _origin(m: Manifest, item: dict) -> SectionOrigin:
    table = f"{TABLE}.lineage"
    sid = field(m, table, item, "snapshot")
    if not is_snapshot_id(sid):
        raise Refusal(f"The manifest {m.path} has a lineage record with a bad snapshot id '{sid}'.")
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
        mine=item.get("mine") is True,
    )


def _record(r: Remix) -> dict:
    return {
        "name": r.name,
        "skill": r.skill,
        "source": r.source,
        **({"mine": True} if r.mine else {}),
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


def _claim(m: Manifest, home: Path, name: str) -> Path:
    """The folder a new remix called `name` will have, refused if the name is bad or taken."""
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
    return folder


def _place(source: Path, folder: Path) -> None:
    """Copy the files a snapshot of `source` would hold to `folder`, whole or not at all.

    The tree is checked as it is copied, so a link that changed since an earlier check is
    refused, and what a snapshot never stores (a `.git`, which may lead anywhere) is not copied.
    """
    folder.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=INCOMING, dir=folder.parent))
    try:
        staging.chmod(0o755)  # mkdtemp makes it private; a remix is read like any folder
        for rel, path in store_files(source):
            dest = staging / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            write_new(dest, store_read(source, path))
            shutil.copymode(path, dest)
        staging.rename(folder)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def create(m: Manifest, store: Store, home: Path, skill: str, name: str) -> Remix:
    """Copy the newest snapshot of `skill` into a new remix folder and record its origins.

    The record goes into `m` unsaved; the caller saves it, and removes `Remix.folder` if that
    fails.
    """
    folder = _claim(m, home, name)
    taken = snapshots.for_skill(m, skill)
    if not taken:
        raise Refusal(f"No skill named '{skill}' has been brought in. Bring it in with 'add'.")
    newest = taken[-1]
    snapshot = store.get(newest.id, skill)
    _place(snapshot, folder)
    remix = Remix(name, skill, newest.source, folder, _origins(snapshot, newest.id, skill))
    save(m, remix)
    return remix


def _origins(snapshot: Path, sid: SnapshotId, skill: str) -> list[SectionOrigin]:
    """Every section of the snapshot as an origin: a remix keeps track of all of them."""
    return [
        SectionOrigin(s.key, sid, s.key, skill, sections.text_hash(s.text))
        for s in sections.split(snapshot)
    ]


def link_folder(
    m: Manifest,
    store: Store,
    home: Path,
    folder: Path,
    snapshot: SnapshotId,
    skill: str,
    source: str,
    name: str,
) -> Remix:
    """Record the skill in `folder` as a remix of `snapshot`, working on a copy of it.

    Every section of the snapshot is an origin, as with `create`: a section the folder no longer
    has (deleted, renamed, or added upstream after the copy was made) shows as gone, so its
    upstream changes are never dropped. Sections only the folder has are the person's own.
    `folder` itself is copied, never moved or changed. As with `create`, the record goes into `m`
    unsaved.
    """
    target = _claim(m, home, name)
    origins = _origins(store.get(snapshot, skill), snapshot, skill)
    _place(folder, target)
    remix = Remix(name, skill, source, target, origins)
    save(m, remix)
    return remix
