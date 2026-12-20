"""Installs: a remix written into a tool's skills folder, recorded as `[[compostskills.install]]`.

A folder compostskills didn't install, or one it installed that was changed since, is never
written over unasked (Q3). With `replace`, that folder is first kept as a snapshot of a local
source named `replaced:<tool>:<place>:<name>`, so it can be restored, and then the install goes
ahead. Files in a remix that are code are copied like any other file and never run (Q4).
"""

from dataclasses import dataclass
from pathlib import Path

from compostskills import notice, remixes, snapshots, sources, tools
from compostskills.context import Context
from compostskills.errors import Refusal
from compostskills.manifest import Manifest, field
from compostskills.store import SnapshotId, Store, UnsafePath, check_tree, holds_unkept
from compostskills.tools.folder import Folder

TABLE = "install"


@dataclass(frozen=True)
class Kept:
    """The folder an install replaced, kept as a snapshot."""

    source: str
    snapshot: SnapshotId
    folder: Path  # where the snapshot's files are stored


@dataclass(frozen=True)
class Installed:
    path: Path
    tool: str  # as a person knows it
    place: tools.Place
    kept: Kept | None


def _sources(m: Manifest, r: remixes.Remix) -> list[sources.Source]:
    """The remix's own source first, then any other source one of its sections came from."""
    taken = {o.snapshot for o in r.origins}
    fed = {s.source for s in snapshots.for_skill(m, r.skill) if s.id in taken} - {r.source}
    return [sources.get(m, r.source)] + [s for s in sources.all(m) if s.name in fed]


def _record(m: Manifest, item: dict[str, str]) -> None:
    """Record an install, in place of an earlier one of the same tool at the same folder."""
    others = [
        i
        for i in m.items(TABLE)
        if (field(m, TABLE, i, "tool"), field(m, TABLE, i, "path")) != (item["tool"], item["path"])
    ]
    m.replace(TABLE, [*others, item])


def _source_name(m: Manifest, base: str) -> str:
    """`base`, or `base:2`, `base:3`... when a folder at the same place was replaced before."""
    taken = {s.name for s in sources.all(m)}
    name, n = base, 1
    while name in taken:
        n += 1
        name = f"{base}:{n}"
    return name


def _keep(m: Manifest, store: Store, tool: str, place: tools.Place, dest: Path) -> Kept:
    """Store `dest` as a snapshot of a new local source, and save the manifest recording it."""
    try:
        sid, created = store.keep(dest, dest.name)
    except UnsafePath as unsafe:
        what = "the folder" if unsafe.path == "." else unsafe.path
        raise Refusal(
            f"{dest} can't be kept as a snapshot, so it can't be replaced safely: {what} "
            f"{unsafe.why}. Nothing was changed."
        ) from None
    name = _source_name(m, f"replaced:{tool}:{place.label()}:{dest.name}")
    try:
        sources.add(m, sources.Source(name, "local", None, None, "unknown", None))
        # recorded under the source's own name, so a skill brought in as dest.name never
        # picks this snapshot up as its newest, and no remix's NOTICE takes this source in
        snapshots.record(m, snapshots.SnapshotRecord(sid, name, name, ".", None))
        m.save()
    except BaseException:
        if created:
            store.discard(sid)
        raise
    return Kept(name, sid, store.get(sid, dest.name))


def _check_dest(adapter: tools.ToolAdapter, dest: Path, replace: bool) -> bool:
    """Whether `dest` has to be kept before the install; refused when it may not be replaced."""
    if dest.is_symlink() or (dest.exists() and not dest.is_dir()):
        what = "a link" if dest.is_symlink() else "not a folder"
        raise Refusal(
            f"{dest} is {what}, so compostskills won't install over it, even with --replace. "
            "Nothing was changed. Move it away yourself to install here."
        )
    if not dest.exists():
        return False
    if adapter.owns(dest) and not adapter.edited(dest):
        return False
    if holds_unkept(dest):  # before any advice to use --replace, which couldn't keep it either
        raise Refusal(
            f"{dest} holds a .git, which a snapshot can't keep, so it can't be replaced safely. "
            "Nothing was changed. Move the folder away yourself to install here."
        )
    if replace:
        return True
    why = (
        "was changed after compostskills installed it"
        if adapter.owns(dest)
        else "holds a skill compostskills didn't install"
    )
    raise Refusal(
        f"{dest} {why}. Nothing was changed. To replace it on purpose, run the same command "
        "with --replace: compostskills keeps a snapshot of the folder first, so it can be restored."
    )


def install(
    ctx: Context,
    m: Manifest,
    store: Store,
    remix: str,
    tool: str | None,
    project: Path | None,
    replace: bool,
    to: Path | None = None,
) -> Installed:
    """Write the remix `remix` into `tool`'s skills folder, personal or in `project`, or, with no
    tool, into the folder `to` as `to/<remix>`.

    Saves the manifest: first the kept snapshot of a replaced folder, so it is recorded before
    the folder goes, then the install record once the install is in place.
    """
    adapter: tools.ToolAdapter = Folder() if tool is None else tools.get(tool)
    r = remixes.get(m, ctx.home, remix)
    if not r.folder.is_dir() or r.folder.is_symlink():
        raise Refusal(f"The folder of remix '{r.name}' is missing: nothing is at {r.folder}.")
    try:
        check_tree(r.folder)
    except UnsafePath as unsafe:
        what = "its folder" if unsafe.path == "." else unsafe.path
        raise Refusal(
            f"Can't install remix '{r.name}': {what} {unsafe.why}. Nothing was installed."
        ) from None
    for name in sorted(adapter.reserved):
        if (r.folder / name).exists():  # check_tree has refused links already
            raise Refusal(
                f"Can't install remix '{r.name}': it holds {name}, which an install writes for "
                "itself. Rename or remove that file. Nothing was installed."
            )
    if (r.folder / "NOTICE").is_dir():
        raise Refusal(
            f"Can't install remix '{r.name}': it holds a folder named NOTICE, where an install "
            "writes the NOTICE file. Rename that folder. Nothing was installed."
        )
    if to is not None:
        place = tools.Place("folder", to)
    elif project is not None:
        place = tools.Place("project", project)
    else:
        place = tools.Place("personal")
    dest = adapter.skill_folder(ctx.user_home, place, r.name)
    own = ctx.home.resolve()
    if place.kind == "folder" and (dest == own or dest in own.parents):
        raise Refusal(
            f"Installing remix '{r.name}' at {dest} would write over compostskills' own folder "
            f"{own}. Nothing was installed. Name another folder."
        )
    text = notice.render(_sources(m, r))
    must_keep = _check_dest(adapter, dest, replace)
    kept = _keep(m, store, adapter.name, place, dest) if must_keep else None
    origins = " ".join(sorted({o.snapshot for o in r.origins}))
    adapter.install(r.folder, dest, text, {"remix": r.name, "skill": r.skill, "from": origins})
    item = {"remix": r.name, "tool": adapter.name, "place": place.kind, "path": str(dest)}
    if place.kind != "personal":
        item[place.kind] = str(place.project)
    _record(m, item)
    m.save()
    return Installed(dest, adapter.title, place, kept)
