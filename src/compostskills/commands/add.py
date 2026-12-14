"""`compostskills add`: bring skills in and keep an exact snapshot of each."""

import argparse
import shutil
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from compostskills import license, manifest, remixes, sections, skills, snapshots, sources, upstream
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
    parser.add_argument(
        "--from",
        dest="link",
        metavar="OWNER/REPO/PATH",
        help="with --path: the skill on GitHub that this folder is an edited copy of",
    )
    parser.add_argument("--name", help="what to call this source (default: the repo or folder)")
    parser.add_argument(
        "--as",
        dest="remix_name",
        metavar="NAME",
        help="with --from: what to call the remix (default: the folder's name)",
    )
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


def _fetch(args: argparse.Namespace, ctx: Context, repo: str) -> tuple[sources.Source, Path, str]:
    """`repo` at its current version: its source record, its files, and where it came from."""
    adapter = upstream.github_adapter(ctx)
    try:
        version = adapter.current_version(repo)
        tree = adapter.fetch(repo, version)
    except upstream.UpstreamUnreachable as unreachable:
        raise Refusal(f"{unreachable.message} Nothing was added.") from unreachable
    name, copyright_line = license.detect(tree)
    source = sources.Source(
        name=args.name or repo,
        kind="github",
        repo=repo,
        version=version,
        license=name,
        copyright=copyright_line,
    )
    return source, tree, f"from {repo} at version {version[:12]}, license {name}"


def _github(args: argparse.Namespace, ctx: Context) -> tuple[sources.Source, list[_Found], str]:
    repo = upstream.parse_repo(args.repo)
    source, tree, origin = _fetch(args, ctx, repo)
    found = _skills(tree, repo.partition("/")[2])
    if not found:
        raise Refusal(f"No skills in {repo}: no folder in it holds a SKILL.md. Nothing was added.")
    return source, found, origin


def _upstream_skill(text: str) -> tuple[str, str]:
    """`owner/repo` and the skill's path inside it ("." for the top) from `owner/repo[/path]`."""
    parts = text.strip().strip("/").split("/")
    bad = Refusal(
        f"'{text}' is not a skill in a GitHub repo. Give it as owner/repo/path/to/skill, "
        "or owner/repo for a skill at the top of the repo."
    )
    if any(part in ("", ".", "..") for part in parts):  # parse_repo refuses a lone part
        raise bad
    try:
        repo = upstream.parse_repo("/".join(parts[:2]))
    except Refusal:
        raise bad from None
    return repo, "/".join(parts[2:]) or "."


def _link(args: argparse.Namespace, ctx: Context) -> int:
    """Bring in the upstream skill named by --from, and record --path's folder as a remix of it."""
    if args.repo is not None:
        raise Refusal("Give --from with a folder in --path, not with a repo.")
    if args.path is None:
        raise Refusal("--from links a skill folder to where it came from: give it with --path.")
    folder = args.path.resolve()
    if not (folder / sections.SKILL_FILE).is_file():
        raise Refusal(f"No skill at {folder}: --from links one skill folder holding a SKILL.md.")
    repo, inside = _upstream_skill(args.link)
    try:
        check_tree(folder)
    except UnsafePath as unsafe:
        raise unsafe.in_skill(folder.name) from unsafe
    source, tree, origin = _fetch(args, ctx, repo)
    top = tree.resolve()
    where = "the top" if inside == "." else inside
    nothing = Refusal(
        f"No skill at {where} of {repo}: no folder there holds a SKILL.md. Nothing was added."
    )
    try:
        found = (tree / inside).resolve(strict=True)
    except (OSError, RuntimeError):  # missing, or a loop of links (RuntimeError before 3.13)
        raise nothing from None
    if not (found / sections.SKILL_FILE).is_file() or not found.is_relative_to(top):
        raise nothing
    inside = found.relative_to(top).as_posix()  # where a link inside the repo really leads
    skill = repo.partition("/")[2] if inside == "." else PurePosixPath(inside).name
    m = manifest.open(ctx)
    sources.add(m, source)
    store = Store(ctx.home)
    try:
        sid, created = store.keep(found, skill)
    except UnsafePath as unsafe:  # keep checks the skill folder before it writes anything
        raise unsafe.in_skill(skill) from unsafe
    try:
        snapshots.record(
            m, snapshots.SnapshotRecord(sid, source.name, skill, inside, source.version)
        )
        remix = remixes.link_folder(
            m,
            store,
            ctx.home,
            folder,
            sid,
            skill,
            source.name,
            folder.name if args.remix_name is None else args.remix_name,
        )
        try:
            m.save()
        except BaseException:
            shutil.rmtree(remix.folder, ignore_errors=True)
            raise
    except BaseException:
        if created:
            store.discard(sid)
        raise
    print(f"Added '{source.name}' {origin}:", file=ctx.out)
    print(f"  {skill}  {sid}", file=ctx.out)
    print(
        f"Linked {folder} as remix '{remix.name}' of {skill}. Your folder was not changed; "
        f"the remix is a copy at {remix.folder}.",
        file=ctx.out,
    )
    print(f"'compostskills lineage {remix.name}' shows what you changed.", file=ctx.out)
    _warn_unlicensed(source, ctx)
    return OK


def _warn_unlicensed(source: sources.Source, ctx: Context) -> None:
    if source.license == license.NONE_FOUND:
        print(
            f"Warning: '{source.name}' has no license file. You can remix its skills for "
            "yourself, but remixes of it cannot be shared.",
            file=ctx.err,
        )


def run(args: argparse.Namespace, ctx: Context) -> int:
    if args.link is not None:
        return _link(args, ctx)
    if args.remix_name is not None:
        raise Refusal("--as names the remix that --from makes: give it with --from.")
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
    _warn_unlicensed(source, ctx)
    return OK
