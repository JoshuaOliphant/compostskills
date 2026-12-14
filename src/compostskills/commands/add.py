"""`compostskills add`: bring skills in and keep an exact snapshot of each."""

import argparse
from dataclasses import dataclass
from pathlib import Path

from compostskills import license, manifest, skills, snapshots, sources, upstream
from compostskills.context import Context
from compostskills.errors import OK, Refusal
from compostskills.store import SnapshotId, Store, UnsafePath, check_tree


def register(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser("add", help="bring in skills and keep a snapshot of each")
    parser.add_argument(
        "repo", nargs="?", metavar="OWNER/REPO", help="a GitHub repo to bring every skill in from"
    )
    parser.add_argument(
        "--path",
        type=Path,
        metavar="FOLDER",
        help="a skill folder, or a folder of skill folders",
    )
    parser.add_argument("--name", help="what to call this source (default: the repo or folder)")
    parser.set_defaults(func=run)


@dataclass(frozen=True)
class _Found:
    name: str
    folder: Path
    path: str  # where the skill sits inside the source, POSIX, "." for the source itself


def _skills(tree: Path, root_name: str) -> list[_Found]:
    found = [
        _Found(
            root_name if folder == tree else folder.name,
            folder,
            "." if folder == tree else folder.relative_to(tree).as_posix(),
        )
        for folder in skills.find(tree)
    ]
    seen: dict[str, str] = {}
    for f in found:
        if f.name in seen:
            raise Refusal(
                f"Two skills are both named '{f.name}' ({seen[f.name]} and {f.path}). "
                "Nothing was added."
            )
        seen[f.name] = f.path
    return found


def _local(args: argparse.Namespace) -> tuple[sources.Source, list[_Found], str]:
    folder = args.path.resolve()
    if not folder.is_dir():
        raise Refusal(f"No folder at {folder}.")
    found = _skills(folder, folder.name)
    if not found:
        raise Refusal(f"No skills in {folder}: no folder in it holds a SKILL.md.")
    source = sources.Source(
        name=args.name or folder.name,
        kind="local",
        repo=None,
        version=None,
        license="unknown",
        copyright=None,
    )
    return source, found, f"from {folder}"


def _github(args: argparse.Namespace, ctx: Context) -> tuple[sources.Source, list[_Found], str]:
    repo = upstream.parse_repo(args.repo)
    adapter = upstream.github_adapter(ctx)
    try:
        version = adapter.current_version(repo)
        tree = adapter.fetch(repo, version)
    except upstream.UpstreamUnreachable as unreachable:
        raise Refusal(f"{unreachable.message} Nothing was added.") from unreachable
    found = _skills(tree, repo.partition("/")[2])
    if not found:
        raise Refusal(f"No skills in {repo}: no folder in it holds a SKILL.md. Nothing was added.")
    name, copyright_line = license.detect(tree)
    source = sources.Source(
        name=args.name or repo,
        kind="github",
        repo=repo,
        version=version,
        license=name,
        copyright=copyright_line,
    )
    return source, found, f"from {repo} at version {version[:12]}, license {name}"


def run(args: argparse.Namespace, ctx: Context) -> int:
    if args.repo is None and args.path is None:
        raise Refusal("Give a GitHub repo as owner/repo, or a folder with --path.")
    if args.repo is not None and args.path is not None:
        raise Refusal("Give a GitHub repo or a folder with --path, not both.")
    source, found, origin = _github(args, ctx) if args.repo is not None else _local(args)
    for f in found:
        try:
            check_tree(f.folder)
        except UnsafePath as unsafe:
            raise unsafe.in_skill(f.name) from unsafe
    m = manifest.open(ctx)
    sources.add(m, source)
    store = Store(ctx.home)
    taken: list[tuple[str, SnapshotId]] = []
    new: list[SnapshotId] = []  # stored by this run: removed again if a later skill is refused
    try:
        for f in found:
            try:
                sid, created = store.keep(f.folder, f.name)
            except UnsafePath as unsafe:  # the folder changed after it was checked
                raise unsafe.in_skill(f.name) from unsafe
            if created:
                new.append(sid)
            record = snapshots.SnapshotRecord(sid, source.name, f.name, f.path, source.version)
            snapshots.record(m, record)
            taken.append((f.name, sid))
        m.save()
    except BaseException:
        for sid in new:
            store.discard(sid)
        raise
    print(f"Added '{source.name}' {origin}:", file=ctx.out)
    for name, sid in taken:
        print(f"  {name}  {sid}", file=ctx.out)
    if source.license == license.NONE_FOUND:
        print(
            f"Warning: '{source.name}' has no license file. You can remix its skills for "
            "yourself, but remixes of it cannot be shared.",
            file=ctx.err,
        )
    return OK
