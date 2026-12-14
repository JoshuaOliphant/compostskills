"""Drift: what changed upstream since a source's recorded version, as update cards.

For a GitHub source whose upstream has moved, the new version's skills are stored as snapshots
and recorded as the source's pending version. Each remix taken from the source is compared,
section by section, between the snapshot it came from and the same skill at the new version.
A section that changed becomes an update card. Every other changed file in the repo, outside
the skills that fed a remix, is listed once as a change that feeds nothing of yours.
"""

import difflib
import os
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from compostskills import lineage, pending, remixes, sections, skills, snapshots, upstream
from compostskills.context import Context
from compostskills.errors import Refusal
from compostskills.manifest import Manifest
from compostskills.remixes import Remix
from compostskills.sources import Source
from compostskills.store import IGNORED_FILES, SnapshotId, Store, UnsafePath

CardKind = Literal["changed", "added", "removed"]
State = Literal["local", "up_to_date", "changed", "unreachable"]

# A file added with one of these endings is code, whether or not it is marked to run (Q4).
CODE_SUFFIXES = (".py", ".sh", ".js", ".ts")
CODE_FOLDER = "scripts/"


@dataclass(frozen=True)
class UpdateCard:
    source: str
    remix: str
    section: str  # the section's key in the snapshot it came from
    kind: CardKind
    diff: str
    user_edited: bool
    code_files: list[str]
    old_snapshot: SnapshotId
    new_snapshot: SnapshotId


@dataclass(frozen=True)
class SourceReport:
    source: str
    state: State
    cards: list[UpdateCard]
    feeds_nothing: list[str]
    error: str | None
    version: str | None = None  # the version recorded for the source
    new_version: str | None = None  # the upstream's version now, when it has moved
    notes: list[str] = field(default_factory=list)


def code_flag(rel: str, *, added: bool, executable: bool) -> bool:
    """Whether a file change adds or changes code (Q4).

    Changing a file that can run is code, and so is adding one; adding a file under `scripts/`
    or ending in .py, .sh, .js or .ts is code too. `rel` is the file's path in the skill.
    """
    if executable:
        return True
    return added and (rel.startswith(CODE_FOLDER) or rel.endswith(CODE_SUFFIXES))


def _executable(folder: Path, rel: str) -> bool:
    return bool((folder / rel).stat().st_mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH))


def _is_text(text: str) -> bool:
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:  # bytes that are not UTF-8 read back as lone surrogates
        return False
    return True


def _diff(skill: str, old: str, new: str, now_runs: bool | None) -> str:
    if old == new:
        return (
            "Only whether the file can run changed: it now can."
            if now_runs
            else "Only whether the file can run changed: it no longer can."
        )
    if not (_is_text(old) and _is_text(new)):
        return "The file's bytes changed. They are not text, so no lines are shown."
    lines = difflib.unified_diff(
        old.splitlines(),
        new.splitlines(),
        f"{skill} as your remix took it",
        f"{skill} upstream now",
        lineterm="",
    )
    return "\n".join(lines)


def cards_for_remix(
    r: Remix, old: Path, new: Path, old_sid: SnapshotId, new_sid: SnapshotId, source: str
) -> list[UpdateCard]:
    """A card for each section remix `r` took from `old` that is different in `new`.

    `old` and `new` are the skill's folders in the snapshots `old_sid` and `new_sid`. A card says
    whether the person has changed that section in their remix (edited it, removed it, or put a
    heading of their own in its place) and which of its files add or change code.
    """
    before = {s.key: s.text for s in sections.split(old)}
    after = {s.key: s.text for s in sections.split(new)}
    touched = {e.key for e in lineage.classify(r) if e.status != "unchanged"}
    cards: list[UpdateCard] = []
    for o in r.origins:
        if o.snapshot != old_sid or o.source_key not in before or o.source_key not in after:
            continue  # from another snapshot, or no longer in the new one (OLI-444's cards)
        old_text, new_text = before[o.source_key], after[o.source_key]
        code: list[str] = []
        now_runs: bool | None = None
        if o.source_key.startswith(sections.FILE_PREFIX):
            rel = o.source_key.removeprefix(sections.FILE_PREFIX)
            ran, runs = _executable(old, rel), _executable(new, rel)
            if old_text == new_text and ran == runs:
                continue
            now_runs = runs
            if code_flag(rel, added=False, executable=ran or runs):
                code.append(rel)
        elif old_text == new_text:
            continue
        cards.append(
            UpdateCard(
                source=source,
                remix=r.name,
                section=o.source_key,
                kind="changed",
                diff=_diff(o.skill, old_text, new_text, now_runs),
                user_edited=o.key in touched,
                code_files=code,
                old_snapshot=old_sid,
                new_snapshot=new_sid,
            )
        )
    return cards


def _tree(root: Path) -> dict[str, tuple[str, bytes | str, bool]]:
    """Every file and link in a fetched repo tree: what it holds and whether it can run."""
    found: dict[str, tuple[str, bytes | str, bool]] = {}
    for here, dirnames, filenames in os.walk(root):  # a fetched tree never holds a .git
        for name in [*dirnames, *filenames]:
            path = Path(here) / name
            rel = path.relative_to(root).as_posix()
            if name in IGNORED_FILES:
                continue
            if path.is_symlink():
                found[rel] = ("link", os.readlink(path), False)
            elif path.is_file():
                found[rel] = ("file", path.read_bytes(), _executable(root, rel))
    return found


def _feeds_nothing(old: Path, new: Path, fed: set[str]) -> list[str]:
    """Paths that differ between two repo trees, outside the skill folders in `fed`."""
    before, after = _tree(old), _tree(new)

    def fed_by(rel: str) -> bool:
        return any(p == "." or rel == p or rel.startswith(p + "/") for p in fed)

    return sorted(
        rel
        for rel in before.keys() | after.keys()
        if before.get(rel) != after.get(rel)
        if not fed_by(rel)
    )


def _keep_all(
    store: Store, repo: str, version: str, tree: Path
) -> list[tuple[skills.Found, SnapshotId]]:
    """Store every skill in the repo's tree at `version`.

    A tree that can't be read as skills is reported like an upstream that can't be reached.
    """
    at = f"version {version[:12]}"
    try:
        found = skills.named(tree, repo.partition("/")[2])
    except skills.DuplicateSkill as duplicate:
        raise upstream.UpstreamUnreachable(repo, f"at {at}, {duplicate.reason}") from None
    kept: list[tuple[skills.Found, SnapshotId]] = []
    for f in found:
        try:
            kept.append((f, store.keep(f.folder, f.name)[0]))
        except UnsafePath as unsafe:
            what = (
                f"skill '{f.name}'" if unsafe.path == "." else f"{unsafe.path} in skill '{f.name}'"
            )
            raise upstream.UpstreamUnreachable(repo, f"at {at}, {what} {unsafe.why}") from None
    return kept


def check_source(ctx: Context, m: Manifest, store: Store, source: Source) -> SourceReport:
    """What changed upstream of `source` since its recorded version.

    Records the pending version as a side effect when the upstream has moved.
    """
    adapter = upstream.adapter_for(source, ctx)
    if adapter is None or source.repo is None or source.version is None:
        return SourceReport(source.name, "local", [], [], None)
    repo = source.repo
    try:
        version = adapter.current_version(repo)
        if version == source.version:
            return SourceReport(source.name, "up_to_date", [], [], None, source.version)
        new_tree = adapter.fetch(repo, version)
        old_tree = adapter.fetch(repo, source.version)
        kept = _keep_all(store, repo, version, new_tree)
    except upstream.UpstreamUnreachable as unreachable:
        return SourceReport(source.name, "unreachable", [], [], unreachable.message, source.version)
    pending.record(m, pending.Pending(source.name, version, {f.name: sid for f, sid in kept}))
    at_path = {f.path: (f, sid) for f, sid in kept}
    records = {r.id: r for r in snapshots.for_source(m, source.name)}
    cards: list[UpdateCard] = []
    notes: list[str] = []
    fed: set[str] = set()
    for r in remixes.all(m, ctx.home):
        if r.source != source.name:
            continue
        for old_sid in dict.fromkeys(o.snapshot for o in r.origins):
            record = records.get(old_sid)
            if record is None:
                raise Refusal(
                    f"Remix '{r.name}' came from snapshot {old_sid}, which the manifest "
                    f"{m.path} does not record for source '{source.name}'."
                )
            fed.add(record.path)
            if record.path not in at_path:
                notes.append(
                    f"{record.skill}, which remix '{r.name}' came from, is no longer at "
                    f"{record.path} upstream."
                )
                continue
            f, new_sid = at_path[record.path]
            old = store.get(old_sid, record.skill)
            new = store.get(new_sid, f.name)
            cards += cards_for_remix(r, old, new, old_sid, new_sid, source.name)
    return SourceReport(
        source.name,
        "changed",
        cards,
        _feeds_nothing(old_tree, new_tree, fed),
        None,
        source.version,
        version,
        notes,
    )
