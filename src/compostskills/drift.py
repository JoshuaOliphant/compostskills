"""Drift: what changed upstream since a source's recorded version, as update cards.

For a GitHub source whose upstream has moved, the new version's skills are stored as snapshots
and recorded as the source's pending version. Each remix taken from the source is compared,
section by section, between the snapshot it came from and the same skill at the new version.
A section a remix took that changed or was removed, and every section added upstream, becomes
an update card. Any other change inside a skill that fed a remix (a section no remix took, or
whether SKILL.md can run) gets a note, so none is dropped. Every other changed file in the repo
is listed once as a change that feeds nothing of yours.
"""

import difflib
import os
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from compostskills import lineage, pending, remixes, sections, snapshots, upstream
from compostskills.context import Context
from compostskills.errors import Refusal
from compostskills.manifest import Manifest
from compostskills.remixes import Remix
from compostskills.sections import SKILL_FILE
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


HEADERS: dict[CardKind, str] = {
    "changed": "changed upstream",
    "added": "new in upstream",
    "removed": "removed upstream",
}


def label(section: str) -> str:
    """How a section is named to a person: a file by its path, anything else by its key."""
    return section.removeprefix(sections.FILE_PREFIX)


def describe(card: UpdateCard) -> str:
    """A card's one-line header: `<remix>, <section>: <what happened upstream>`."""
    return f"{card.remix}, {label(card.section)}: {HEADERS[card.kind]}"


def headline(card: UpdateCard) -> str:
    """`describe`, and the code files the card adds or changes, for a list of cards (Q4)."""
    code = f". Adds or changes code: {', '.join(card.code_files)}" if card.code_files else ""
    return describe(card) + code


CODE_NOTE = " It adds or changes code."


def code_flag(rel: str, *, added: bool, executable: bool) -> bool:
    """Whether a file change adds or changes code (Q4).

    Changing a file that can run is code, and so is adding one; adding a file under `scripts/`
    or ending in .py, .sh, .js or .ts is code too. `rel` is the file's path in the skill.
    """
    if executable:
        return True
    return added and (rel.startswith(CODE_FOLDER) or rel.endswith(CODE_SUFFIXES))


def executable(folder: Path, rel: str) -> bool:
    return bool((folder / rel).stat().st_mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH))


def diff(was: str, now: str, old: str, new: str, now_runs: bool | None) -> str:
    """The change to one section, from `old`, named `was`, to `new`, named `now`.

    `now_runs` is set when whether the file can run changed.
    """
    ran = (
        []
        if now_runs is None
        else [f"Whether the file can run changed: it {'now can' if now_runs else 'no longer can'}."]
    )
    if old == new:  # only whether it can run changed, or an empty file came or went
        return ran[0] if ran else "The file is empty."
    if not (sections.is_text(old) and sections.is_text(new)):
        return "\n".join(
            [*ran, "The file's bytes changed. They are not text, so no lines are shown."]
        )
    lines = difflib.unified_diff(
        old.splitlines(),
        new.splitlines(),
        was,
        now,
        lineterm="",
    )
    return "\n".join([*ran, *lines])


def cards_for_remix(
    store: Store,
    r: Remix,
    old: Path,
    new: Path,
    old_sid: SnapshotId,
    new_sid: SnapshotId,
    source: str,
) -> list[UpdateCard]:
    """A card for each upstream change, between `old` and `new`, to a section remix `r` took.

    `old` and `new` are the folders of `r`'s skill in the snapshots `old_sid` and `new_sid`, and
    `r` took sections from `old_sid`. A section it took that is different in `new` is a "changed"
    card, one gone from `new` a "removed" card, and every section only `new` has an "added"
    card. A card says whether the person has changed that section in their remix (for an added
    one: whether the remix already has a section of that name) and which files add or change
    code. Cards follow the old version's order, then the new sections in theirs.
    """
    before = {s.key: s.text for s in sections.split(old)}
    after = {s.key: s.text for s in sections.split(new)}
    entries = lineage.classify(r, store)
    touched = {e.key for e in entries if e.status != "unchanged"}
    held = {e.key for e in entries if e.status in ("unchanged", "edited", "yours")}
    taken = {o.source_key: o for o in r.origins if o.snapshot == old_sid}
    cards: list[UpdateCard] = []
    for key in dict.fromkeys([*before, *after]):
        is_file = key.startswith(sections.FILE_PREFIX)
        rel = key.removeprefix(sections.FILE_PREFIX) if is_file else SKILL_FILE
        if key not in before:
            kind: CardKind = "added"
            edited, old_text, new_text, now_runs = key in held, "", after[key], None
            code = code_flag(rel, added=True, executable=executable(new, rel))
        elif key not in taken:
            continue  # a part no remix took: a note
        elif key not in after:
            kind, old_text, new_text, now_runs = "removed", before[key], "", None
            edited = taken[key].key in touched
            code = not is_file and executable(old, rel)  # taking a file away adds no code
        else:
            old_text, new_text = before[key], after[key]
            ran, runs = executable(old, rel), executable(new, rel)
            if old_text == new_text and (ran == runs or not is_file):
                continue  # SKILL.md's own mode is one note for the skill, not a card per section
            kind, edited = "changed", taken[key].key in touched
            now_runs = runs if is_file and ran != runs else None
            code = code_flag(rel, added=False, executable=ran or runs)
        cards.append(
            UpdateCard(
                source=source,
                remix=r.name,
                section=key,
                kind=kind,
                diff=diff(
                    f"{r.skill} as your remix took it",
                    f"{r.skill} upstream now",
                    old_text,
                    new_text,
                    now_runs,
                ),
                user_edited=edited,
                code_files=[rel] if code else [],
                old_snapshot=old_sid,
                new_snapshot=new_sid,
            )
        )
    return cards


def _uncovered(skill: str, old: Path, new: Path, carded: set[str]) -> list[str]:
    """A note for each change between two versions of a fed skill that no card shows.

    That is a section no remix took, changed or removed upstream, and a change to whether
    SKILL.md can run. Every added section is a card, for each remix of the skill.
    """
    before = {s.key: s.text for s in sections.split(old)}
    after = {s.key: s.text for s in sections.split(new)}
    notes: list[str] = []
    for key in dict.fromkeys([*before, *after]):
        is_file = key.startswith(sections.FILE_PREFIX)
        name = key.removeprefix(sections.FILE_PREFIX)
        rel = name if is_file else SKILL_FILE  # a heading lives in SKILL.md, which can run too
        ran = key in before and executable(old, rel)
        runs = key in after and executable(new, rel)
        if key in carded or (before.get(key) == after.get(key) and (ran == runs or not is_file)):
            continue  # SKILL.md's own mode is one note for the skill, below
        if key not in after:
            what, code = "was removed upstream", not is_file and ran  # SKILL.md itself changed
        else:
            what = "changed upstream, in a part no remix of yours took"
            code = code_flag(rel, added=False, executable=ran or runs)
        notes.append(f"{skill}: {name} {what}." + (CODE_NOTE if code else ""))
    if executable(old, SKILL_FILE) != executable(new, SKILL_FILE):
        can = "now can" if executable(new, SKILL_FILE) else "no longer can"
        notes.append(f"{skill}: whether {SKILL_FILE} can run changed: it {can}." + CODE_NOTE)
    return notes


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
                found[rel] = ("file", path.read_bytes(), executable(root, rel))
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


def _keep(
    store: Store, repo: str, version: str, tree: Path, wanted: dict[str, str]
) -> dict[str, tuple[str, SnapshotId]]:
    """Store each skill in `wanted` (path to name) that is still in the repo's tree at `version`.

    Only the skills the source was taken for are read, so the rest of the repo can hold anything.
    A wanted skill that can't be stored safely is reported like an upstream that can't be reached.
    """
    kept: dict[str, tuple[str, SnapshotId]] = {}
    for path, name in wanted.items():
        if Path(path).is_absolute() or ".." in Path(path).parts:
            raise Refusal(f"The skill '{name}' is recorded at {path}, which is outside its source.")
        folder = tree / path
        under = [p for p in [folder, *folder.parents] if p != tree and tree in p.parents]
        if any(p.is_symlink() for p in under[1:]):
            raise upstream.UpstreamUnreachable(
                repo, f"at version {version[:12]}, skill '{name}' sits under a link"
            )
        if folder.is_symlink():  # checked before SKILL.md, which a link would be followed to
            raise upstream.UpstreamUnreachable(
                repo, f"at version {version[:12]}, skill '{name}' is a link"
            )
        if not (folder / SKILL_FILE).is_file():
            continue
        try:
            kept[path] = (name, store.keep(folder, name)[0])
        except UnsafePath as unsafe:
            what = f"skill '{name}'" if unsafe.path == "." else f"{unsafe.path} in skill '{name}'"
            raise upstream.UpstreamUnreachable(
                repo, f"at version {version[:12]}, {what} {unsafe.why}"
            ) from None
    return kept


def check_source(ctx: Context, m: Manifest, store: Store, source: Source) -> SourceReport:
    """What changed upstream of `source` since its recorded version.

    Records the pending version as a side effect when the upstream has moved, and clears it when
    the upstream is back at the recorded version. Anything that stops the check, from the
    upstream or from the manifest and store, is reported as the source's one line. A git too old
    to write a new version out raises instead.
    """
    adapter = upstream.adapter_for(source, ctx)
    if adapter is None or source.repo is None or source.version is None:
        return SourceReport(source.name, "local", [], [], None)
    try:
        version = adapter.current_version(source.repo)
        taken = {r.path for r in snapshots.for_source(m, source.name)}
        if version == source.version:
            pending.clear(m, source.name)
            adapter.check_whole(source.repo, version, taken)
            return SourceReport(source.name, "up_to_date", [], [], None, source.version)
        old_tree = adapter.fetch(source.repo, source.version)
        new_tree = adapter.fetch(source.repo, version)
        try:
            adapter.check_whole(source.repo, version, taken)
        except upstream.UpstreamUnreachable:
            waiting = pending.get(m, source.name)
            if waiting is not None and waiting.version == version:
                pending.clear(m, source.name)  # an earlier release took this version as it came
            raise
        return _compare(ctx, m, store, source, (source.repo, version), old_tree, new_tree)
    except upstream.GitTooOld:
        raise
    except Refusal as stopped:
        return SourceReport(source.name, "unreachable", [], [], stopped.message, source.version)


def _compare(
    ctx: Context,
    m: Manifest,
    store: Store,
    source: Source,
    moved_to: tuple[str, str],
    old_tree: Path,
    new_tree: Path,
) -> SourceReport:
    """Cards, notes and the rest for a source whose upstream (repo, version) has moved."""
    repo, version = moved_to
    records = snapshots.for_source(m, source.name)
    kept = _keep(store, repo, version, new_tree, {r.path: r.skill for r in records})
    moved = pending.Pending(source.name, version, {name: sid for name, sid in kept.values()})
    cards, notes, fed = compare_pending(ctx, m, store, moved)
    pending.record(m, moved)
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


def compare_pending(
    ctx: Context, m: Manifest, store: Store, p: pending.Pending
) -> tuple[list[UpdateCard], list[str], set[str]]:
    """The cards and notes for every remix of `p`'s source, against its pending version.

    Each remix is compared from the snapshots its sections came from to the same skill's
    snapshot in `p`. Also returns the repo paths of the skills that feed a remix. Nothing is
    fetched: cards are worked out again from what is stored, whenever they are needed.
    """
    # Keyed by skill too: two skills with the same files share a snapshot id.
    records = {(r.id, r.skill): r for r in snapshots.for_source(m, p.source)}
    kept = {
        r.path: (r.skill, p.snapshots[r.skill]) for r in records.values() if r.skill in p.snapshots
    }
    cards: list[UpdateCard] = []
    notes: list[str] = []
    carded: dict[tuple[SnapshotId, str, str], set[str]] = {}
    for r in remixes.all(m, ctx.home):
        if r.source != p.source:
            continue
        for old_sid, skill in dict.fromkeys((o.snapshot, o.skill) for o in r.origins):
            record = records.get((old_sid, skill))
            if record is None:
                raise Refusal(
                    f"Remix '{r.name}' came from snapshot {old_sid}, which the manifest "
                    f"{m.path} does not record for source '{p.source}'."
                )
            shown = carded.setdefault((old_sid, record.skill, record.path), set())
            if record.path not in kept:
                notes.append(
                    f"{record.skill}, which remix '{r.name}' came from, is no longer at "
                    f"{record.path} upstream."
                )
                continue
            new_name, new_sid = kept[record.path]
            if new_sid == old_sid:
                continue  # this skill did not change upstream
            made = cards_for_remix(
                store,
                r,
                store.get(old_sid, record.skill),
                store.get(new_sid, new_name),
                old_sid,
                new_sid,
                p.source,
            )
            cards += made
            shown.update(c.section for c in made)
    for (old_sid, skill, path), shown in carded.items():
        if path in kept:  # an unchanged skill has nothing uncovered
            name, new_sid = kept[path]
            old = store.get(old_sid, skill)
            notes += _uncovered(name, old, store.get(new_sid, name), shown)
    return cards, notes, {path for _, _, path in carded}
