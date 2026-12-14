"""Rulings: what the person decided about each update card, and moving a source on.

Each ruling is a `[[compostskills.ruling]]` record, appended and never changed. A card is open
until a ruling names its remix, section, kind and both snapshots. Cards are never stored: they
are worked out again from the source's pending version (`drift.compare_pending`) whenever
they are needed. Adopt changes the remix folder; adapt and ignore leave it to the person.
Once every card is ruled, `advance` moves the source to its pending version.
"""

import os
import stat
import tempfile
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, get_args

from compostskills import drift, lineage, pending, remixes, sections, snapshots, sources
from compostskills.context import Context
from compostskills.drift import CardKind, UpdateCard, describe, headline, label
from compostskills.errors import Refusal
from compostskills.manifest import Manifest, field
from compostskills.remixes import Remix, SectionOrigin
from compostskills.sections import SKILL_FILE, Section
from compostskills.store import SnapshotId, Store, is_snapshot_id

TABLE = "ruling"
Ruling = Literal["adopt", "adapt", "ignore"]
RULINGS: tuple[str, ...] = get_args(Ruling)
KINDS: tuple[str, ...] = get_args(CardKind)


Undo = Callable[[], None]


def _nothing() -> None:
    """Undo for a ruling that changed no file."""


@dataclass(frozen=True)
class RulingRecord:
    remix: str
    section: str  # the card's section key, in the snapshots it compares
    kind: CardKind
    ruling: Ruling
    note: str
    at: str  # ISO 8601 date-time, UTC
    old_snapshot: SnapshotId
    new_snapshot: SnapshotId


def _from(m: Manifest, item: dict) -> RulingRecord:
    kind, ruling = field(m, TABLE, item, "kind"), field(m, TABLE, item, "ruling")
    old, new = field(m, TABLE, item, "old_snapshot"), field(m, TABLE, item, "new_snapshot")
    if (
        kind not in KINDS
        or ruling not in RULINGS
        or not (is_snapshot_id(old) and is_snapshot_id(new))
    ):
        raise Refusal(
            f"The manifest {m.path} has a ruling whose kind, ruling or snapshot ids "
            "compostskills does not know."
        )
    return RulingRecord(
        remix=field(m, TABLE, item, "remix"),
        section=field(m, TABLE, item, "section"),
        kind=kind,
        ruling=ruling,
        note=field(m, TABLE, item, "note"),
        at=field(m, TABLE, item, "at"),
        old_snapshot=SnapshotId(old),
        new_snapshot=SnapshotId(new),
    )


def all(m: Manifest) -> list[RulingRecord]:  # noqa: A001 - like sources.all and remixes.all
    return [_from(m, item) for item in m.items(TABLE)]


def ruling_for(found: list[RulingRecord], card: UpdateCard) -> RulingRecord | None:
    """The ruling in `found` on `card`, if there is one."""
    return next(
        (
            r
            for r in found
            if (r.remix, r.section, r.kind, r.old_snapshot, r.new_snapshot)
            == (card.remix, card.section, card.kind, card.old_snapshot, card.new_snapshot)
        ),
        None,
    )


def _cards(ctx: Context, m: Manifest, store: Store, source: str) -> list[UpdateCard] | None:
    """Every card for `source`'s pending version, ruled or not; None with no pending version."""
    sources.get(m, source)  # refuses a source that is not recorded
    p = pending.get(m, source)
    if p is None:
        return None
    return drift.compare_pending(ctx, m, store, p)[0]


def open_cards(ctx: Context, m: Manifest, store: Store, source: str) -> list[UpdateCard]:
    """The cards for `source`'s pending version that have no ruling yet."""
    found = all(m)
    return [c for c in _cards(ctx, m, store, source) or [] if ruling_for(found, c) is None]


def _no_pending(source: str) -> Refusal:
    return Refusal(
        f"No update cards are waiting for source '{source}'. "
        "Run 'compostskills status' first to see what changed upstream."
    )


def rule(
    ctx: Context, m: Manifest, store: Store, remix: str, section: str, ruling: Ruling, note: str
) -> tuple[RulingRecord, Undo]:
    """Record `ruling` on the open card for `section` of `remix`, applying it if it is adopt.

    `section` is the card's key or, when no key matches, its label (a file by its path). The
    record goes into `m` unsaved; the caller saves it, and calls the returned undo if the save
    fails, which puts back the one file adopt changed.
    """
    if ruling not in RULINGS:
        raise Refusal(f"'{ruling}' is not a ruling. Rule adopt, adapt or ignore.")
    if not note.strip():
        raise Refusal("A ruling needs a note saying why. Nothing was changed.")
    r = remixes.get(m, ctx.home, remix)
    cards = _cards(ctx, m, store, r.source)
    if cards is None:
        raise _no_pending(r.source)
    mine = [c for c in cards if c.remix == remix]
    matched = [c for c in mine if c.section == section] or [
        c for c in mine if label(c.section) == section
    ]
    found = all(m)
    waiting = [c for c in matched if ruling_for(found, c) is None]
    if matched and not waiting:
        raise Refusal(
            f"The card {describe(matched[0])} already has a ruling. "
            "Rulings are never changed. Nothing was changed."
        )
    if not waiting:
        left = [c for c in mine if ruling_for(found, c) is None]
        listed = "".join(f"\n  {headline(c)}" for c in left) or " none."
        raise Refusal(f"No update card for '{section}' in remix '{remix}'. Its open cards:{listed}")
    card = waiting[0]  # keys are unique in a snapshot, and a key beats a file's label
    record = RulingRecord(
        remix=remix,
        section=card.section,
        kind=card.kind,
        ruling=ruling,
        note=note,
        at=datetime.now(UTC).isoformat(timespec="seconds"),
        old_snapshot=card.old_snapshot,
        new_snapshot=card.new_snapshot,
    )
    m.append(TABLE, asdict(record))  # in memory only: a refusal below leaves nothing saved
    return record, _adopt(store, r, card) if ruling == "adopt" else _nothing


def _remix_key(r: Remix, card: UpdateCard, key: str) -> str:
    """The key in the remix of the section that `key` names in the card's old snapshot."""
    return next(
        (o.key for o in r.origins if o.snapshot == card.old_snapshot and o.source_key == key), key
    )


def _write(path: Path, data: bytes, mode: int) -> None:
    """Replace `path` with `data`, whole or not at all."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=".adopt-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.chmod(temp, mode)
        os.replace(temp, path)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise


def _target(r: Remix, rel: str) -> Path:
    """`rel` in the remix folder, refused when a link on the way could lead outside it."""
    path = r.folder / rel
    for p in [*reversed(path.relative_to(r.folder).parents), Path(rel)][1:]:
        if (r.folder / p).is_symlink():
            raise Refusal(
                f"Refused: {p.as_posix()} in remix '{r.name}' is a link, so adopt won't write "
                "through it. Nothing was changed."
            )
    return path


def _keep(path: Path) -> Undo:
    """An undo that puts `path` back as it is now, or takes it away if it is not there."""
    if not path.exists():
        return lambda: path.unlink(missing_ok=True)
    data, mode = path.read_bytes(), stat.S_IMODE(path.stat().st_mode)
    return lambda: _write(path, data, mode)


def _adopt(store: Store, r: Remix, card: UpdateCard) -> Undo:
    """Make the remix match upstream's new version of the card's section; return its undo."""
    new = store.get(card.new_snapshot, r.skill)
    if card.section.startswith(sections.FILE_PREFIX):
        rel = label(card.section)
        path = _target(r, rel)
        if card.kind == "removed":
            if path.is_dir():
                raise Refusal(
                    f"Refused: {rel} in remix '{r.name}' is a folder, so adopt won't remove it. "
                    "Nothing was changed."
                )
            undo = _keep(path)
            path.unlink(missing_ok=True)
            return undo
        source = new / rel
        runs = source.stat().st_mode & (stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        undo = _keep(path)
        _write(path, source.read_bytes(), 0o755 if runs else 0o644)
        return undo
    path = _target(r, SKILL_FILE)
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o644
    text = path.read_bytes().decode("utf-8", "surrogateescape") if path.exists() else ""
    mine = sections.split_text(text)
    key = _remix_key(r, card, card.section)
    keys = [s.key for s in mine]
    if card.kind != "added" and key not in keys:
        renamed = {e.key for e in lineage.classify(r) if e.status == "no_longer"}
        if key in renamed:
            raise Refusal(
                f"Refused: {key} in remix '{r.name}' looks like a heading you renamed, so "
                "adopt can't tell which of your sections to change. Rule adapt and edit your "
                "renamed section yourself, or rename it back first. Nothing was changed."
            )
    if card.kind == "removed":
        mine = [s for s in mine if s.key != key]
    else:
        upstream = [s for s in sections.split(new) if not s.key.startswith(sections.FILE_PREFIX)]
        order = [s.key for s in upstream]
        adopted = Section(key, upstream[order.index(card.section)].text)
        if key in keys:
            mine[keys.index(key)] = adopted
        else:
            mine.insert(_place(r, card, order, keys), adopted)
    ended = [
        s if i == len(mine) - 1 or s.text.endswith("\n") else replace(s, text=s.text + "\n")
        for i, s in enumerate(mine)
    ]
    undo = _keep(path)
    _write(path, sections.join(ended).encode("utf-8", "surrogateescape"), mode)
    return undo


def _place(r: Remix, card: UpdateCard, order: list[str], keys: list[str]) -> int:
    """Where a section upstream added goes: first if it is first upstream, else after the one
    before it upstream, else at the end."""
    before = [_remix_key(r, card, k) for k in order[: order.index(card.section)]]
    if not before:
        return 0
    return keys.index(before[-1]) + 1 if before[-1] in keys else len(keys)


def advance(ctx: Context, m: Manifest, store: Store, source: str) -> None:
    """Move `source` to its pending version, once every card for it has a ruling.

    The pending snapshots are recorded, every remix origin from the source points at the new
    snapshot of its skill, and the pending version is cleared. Nothing is fetched, so the
    version is the one the last status compared against, even if upstream has moved on since.
    Changes go into `m` unsaved; the caller saves them.
    """
    src = sources.get(m, source)
    p = pending.get(m, source)
    if p is None:
        raise _no_pending(source)
    cards = drift.compare_pending(ctx, m, store, p)[0]
    found = all(m)
    waiting = [c for c in cards if ruling_for(found, c) is None]
    if waiting:
        listed = "".join(f"\n  {headline(c)}" for c in waiting)
        raise Refusal(
            f"Source '{source}' still has {len(waiting)} update card"
            f"{'' if len(waiting) == 1 else 's'} with no ruling:{listed}\n"
            "Rule on each with 'compostskills rule <remix> <section> adopt|adapt|ignore "
            '--note "<why>"\'. Nothing was changed.'
        )
    records = snapshots.for_source(m, source)
    latest = {r.skill: r.id for r in records}  # records are in the order they were made
    paths = {r.skill: r.path for r in records}
    for skill, sid in p.snapshots.items():
        if latest.get(skill) != sid:  # recorded again when upstream went back to it
            snapshots.record(
                m, snapshots.SnapshotRecord(sid, source, skill, paths[skill], p.version)
            )
    taken = [  # an added section the person adopted or adapted, on this version's cards only
        t
        for c in cards
        if c.kind == "added" and (t := ruling_for(found, c)) is not None and t.ruling != "ignore"
    ]
    for r in remixes.all(m, ctx.home):
        if r.source == source:
            remixes.save(m, replace(r, origins=_moved(store, r, p, taken)))
    sources.set_version(m, src.name, p.version)
    pending.clear(m, source)


def _moved(
    store: Store, r: Remix, p: pending.Pending, taken: list[RulingRecord]
) -> list[SectionOrigin]:
    """`r`'s origins with each one from its skill's old snapshot moved to the pending one.

    A section gone upstream loses its origin, so the remix's copy is the person's own. A
    section upstream added that the person adopted, or adapted and now has in the remix, gains
    one; adapted and not written, it is left out, so a later section of that name is theirs.
    """
    texts: dict[SnapshotId, dict[str, str]] = {}

    def text(sid: SnapshotId, key: str) -> str | None:
        if sid not in texts:
            texts[sid] = {s.key: s.text for s in sections.split(store.get(sid, r.skill))}
        return texts[sid].get(key)

    moved: list[SectionOrigin] = []
    for o in r.origins:
        new = p.snapshots.get(o.skill)
        if new is None or new == o.snapshot:
            moved.append(o)
        elif (now := text(new, o.source_key)) is not None:
            moved.append(replace(o, snapshot=new, text_hash=sections.text_hash(now)))
    mine = [t for t in taken if t.remix == r.name]
    held = {e.key for e in lineage.classify(r) if e.status == "yours"} if mine else set()
    for t in mine:
        if t.section in held:
            added = text(t.new_snapshot, t.section)
            assert added is not None  # a card's added section is in its new snapshot
            moved.append(
                SectionOrigin(
                    t.section, t.new_snapshot, t.section, r.skill, sections.text_hash(added)
                )
            )
    return moved
