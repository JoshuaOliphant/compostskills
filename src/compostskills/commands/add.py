"""`compostskills add`: bring skills in and keep an exact snapshot of each."""

import argparse
from pathlib import Path

from compostskills import manifest, snapshots, sources
from compostskills.context import Context
from compostskills.errors import OK, Refusal
from compostskills.store import SnapshotId, Store, UnsafePath, check_tree, snapshot_id
from compostskills.tools import skill_folders


def register(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser("add", help="bring in skills and keep a snapshot of each")
    parser.add_argument(
        "--path",
        type=Path,
        required=True,
        metavar="FOLDER",
        help="a skill folder, or a folder of skill folders",
    )
    parser.add_argument("--name", help="what to call this source (default: the folder's name)")
    parser.set_defaults(func=run)


def _skills(folder: Path) -> list[tuple[str, Path, str]]:
    """`(skill name, folder, path inside the source)` for each skill under `folder`."""
    if (folder / "SKILL.md").is_file():
        return [(folder.name, folder, ".")]
    return [(f.name, f, f.name) for f in skill_folders(folder)]


def run(args: argparse.Namespace, ctx: Context) -> int:
    folder = args.path.resolve()
    if not folder.is_dir():
        raise Refusal(f"No folder at {folder}.")
    found = _skills(folder)
    if not found:
        raise Refusal(f"No skills in {folder}: no SKILL.md in it or in the folders just under it.")
    for name, skill_folder, _ in found:
        try:
            check_tree(skill_folder)
        except UnsafePath as unsafe:
            raise unsafe.in_skill(name) from unsafe
    m = manifest.open(ctx)
    source = sources.Source(
        name=args.name or folder.name,
        kind="local",
        repo=None,
        version=None,
        license="unknown",
        copyright=None,
    )
    sources.add(m, source)
    store = Store(ctx.home)
    taken: list[tuple[str, SnapshotId]] = []
    new: list[SnapshotId] = []  # stored by this run: removed again if a later skill is refused
    try:
        for name, skill_folder, path in found:
            try:
                existed = store.has(snapshot_id(skill_folder))
                sid = store.put(skill_folder, name)
            except UnsafePath as unsafe:  # the folder changed after it was checked
                raise unsafe.in_skill(name) from unsafe
            if not existed:
                new.append(sid)
            snapshots.record(m, snapshots.SnapshotRecord(sid, source.name, name, path, None))
            taken.append((name, sid))
        m.save()
    except BaseException:
        for sid in new:
            store.discard(sid)
        raise
    print(f"Added '{source.name}' from {folder}:", file=ctx.out)
    for name, sid in taken:
        print(f"  {name}  {sid}", file=ctx.out)
    return OK
