"""Rulings: what the person decided about each update card, and moving a source on.

Each ruling is a `[[compostskills.ruling]]` record, appended and never changed. A card is open
until a ruling names its remix, section, kind and both snapshots. Cards are never stored: they
are worked out again from the source's pending version (`drift.compare_pending`) whenever
they are needed. Adopt changes the remix folder; adapt and ignore leave it to the person. Adopt
stops before it replaces text of the person's own, unless told to, and then keeps a snapshot of
the remix first, named by the ruling.
Once every card is ruled, `advance` moves the source to its pending version.
"""

import stat
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, get_args

from compostskills import drift, lineage, pending, remixes, sections, snapshots, sources
from compostskills.context import Context
from compostskills.drift import CardKind, UpdateCard, describe, headline, label
from compostskills.errors import Refusal
from compostskills.files import replace_whole
from compostskills.manifest import Manifest, field
from compostskills.remixes import Remix, SectionOrigin
from compostskills.sections import SKILL_FILE, Section
from compostskills.store import DamagedSnapshot, SnapshotId, Store, is_snapshot_id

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
    kept: SnapshotId | None = None  # the remix as it was, when adopt replaced the person's own text


def _from(m: Manifest, item: dict) -> RulingRecord:
    kind, ruling = field(m, TABLE, item, "kind"), field(m, TABLE, item, "ruling")
    old, new = field(m, TABLE, item, "old_snapshot"), field(m, TABLE, item, "new_snapshot")
    kept = item.get("kept")
    if (
        kind not in KINDS
        or ruling not in RULINGS
        or not (is_snapshot_id(old) and is_snapshot_id(new))
        or not (kept is None or is_snapshot_id(kept))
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
        kept=None if kept is None else SnapshotId(kept),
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
    ctx: Context,
    m: Manifest,
    store: Store,
    remix: str,
    section: str,
    ruling: Ruling,
    note: str,
    *,
    replace_mine: bool = False,
) -> tuple[RulingRecord, Undo]:
    """Record `ruling` on the open card for `section` of `remix`, applying it if it is adopt.

    `section` is the card's key or, when no key matches, its label (a file by its path). An
    adopt that would replace text of the person's own is refused unless `replace_mine`; then a
    snapshot of the remix as it was is stored first, and the record names it. The record goes
    into `m` unsaved; the caller saves it, and calls the returned undo if the save fails, which
    puts back the one file adopt changed and drops that snapshot.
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
    change = _adoption(store, r, card, found) if ruling == "adopt" else None
    replaces = change is not None and change.replaces is not None
    if change is not None and replaces and not replace_mine:
        raise _would_replace(r, card, change)
    kept, stored = store.keep(r.folder, r.skill) if replaces else (None, False)
    record = RulingRecord(
        remix=remix,
        section=card.section,
        kind=card.kind,
        ruling=ruling,
        note=note,
        at=datetime.now(UTC).isoformat(timespec="seconds"),
        old_snapshot=card.old_snapshot,
        new_snapshot=card.new_snapshot,
        kept=kept,
    )
    m.append(TABLE, asdict(record))  # in memory only: a failure below leaves nothing saved
    if change is None:
        return record, _nothing
    try:
        put_back = change.make()
    except BaseException:
        if kept is not None and stored:
            store.discard(kept)
        raise
    if kept is None:
        return record, put_back
    return record, _undo_replace(store, r, put_back, kept, stored)


def _would_replace(r: Remix, card: UpdateCard, change: "Change") -> Refusal:
    what = "take it out" if card.kind == "removed" else "replace it"
    return Refusal(
        f"Refused: remix '{r.name}' has your own version of {label(card.section)}, and adopt "
        f"would {what}. Nothing was changed.\n{change.replaces}\n"
        "To take upstream's version anyway, run the same command with --replace: compostskills "
        "keeps a copy of your remix first. To keep yours, rule adapt, then work in what you want "
        "from upstream."
    )


def _undo_replace(store: Store, r: Remix, put_back: Undo, kept: SnapshotId, stored: bool) -> Undo:
    """`put_back`, then drop the copy kept for it; when that fails, the copy stays and is named."""
    copy = store.get(kept, r.skill)

    def undo() -> None:
        try:
            put_back()
        except OSError as error:
            raise Refusal(
                f"The ruling could not be saved, and remix '{r.name}' could not be put back as "
                f"it was: {error.strerror or error}. A copy of it as it was is at {copy}."
            ) from error
        if stored:
            store.discard(kept)

    return undo


def _remix_key(r: Remix, card: UpdateCard, key: str) -> str:
    """The key in the remix of the section that `key` names in the card's old snapshot."""
    return next(
        (o.key for o in r.origins if o.snapshot == card.old_snapshot and o.source_key == key), key
    )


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


@dataclass(frozen=True)
class Change:
    """What adopt does to one file of the remix, worked out in full before anything is written."""

    path: Path
    before: tuple[bytes, int] | None  # its bytes and mode now; None when it isn't there
    after: tuple[bytes, int] | None  # None takes the file away
    replaces: str | None  # what adopt does to text of the person's own, if it replaces any

    def make(self) -> Undo:
        """Write it, and return an undo that puts the file back as it was."""
        _put(self.path, self.after)
        return lambda: _put(self.path, self.before)


def _put(path: Path, state: tuple[bytes, int] | None) -> None:
    if state is None:
        path.unlink(missing_ok=True)
    else:
        replace_whole(path, *state)


def _state(path: Path) -> tuple[bytes, int] | None:
    return (path.read_bytes(), stat.S_IMODE(path.stat().st_mode)) if path.exists() else None


def _text(data: bytes) -> str:
    return data.decode("utf-8", "surrogateescape")


def _upstreams(
    store: Store, r: Remix, card: UpdateCard, found: list[RulingRecord]
) -> set[tuple[str, bool]]:
    """What upstream says in the card's section, and whether that file can run, in each version
    this remix has met: the card's two, and those of its earlier rulings.

    Text a remix holds from any of them is upstream's, such as a section adopted before the
    source moved on, or kept by ignoring a change. A damaged version is left out, so text only
    it could vouch for counts as the person's own.
    """
    met = [card.old_snapshot, card.new_snapshot]
    met += [s for x in found if x.remix == r.name for s in (x.old_snapshot, x.new_snapshot)]
    rel = label(card.section) if card.section.startswith(sections.FILE_PREFIX) else SKILL_FILE
    said: set[tuple[str, bool]] = set()
    for sid in dict.fromkeys(met):
        try:
            folder = store.get(sid, r.skill)
        except DamagedSnapshot:
            continue
        said |= {
            (sections.wording(s.text), drift.executable(folder, rel))
            for s in sections.split(folder)
            if s.key == card.section
        }
    return said


def _replaced(card: UpdateCard, mine: str, after: str, now_runs: bool | None = None) -> str:
    """The person's own text of the card's section against what adopt would leave there."""
    if not (sections.is_text(mine) and sections.is_text(after)):
        return "It isn't text, so no lines are shown."
    name = label(card.section)
    return drift.diff(
        f"{name} in your remix",
        f"{name} after adopt",
        sections.wording(mine),
        sections.wording(after),
        now_runs,
    )


def _adoption(store: Store, r: Remix, card: UpdateCard, found: list[RulingRecord]) -> Change:
    """What makes the remix match upstream's new version of the card's section."""
    upstreams = _upstreams(store, r, card, found)
    if card.section.startswith(sections.FILE_PREFIX):
        return _file_adoption(store, r, card, upstreams)
    return _heading_adoption(store, r, card, {text for text, _ in upstreams})


def _file_adoption(
    store: Store, r: Remix, card: UpdateCard, upstreams: set[tuple[str, bool]]
) -> Change:
    """Adopt takes what upstream changed in the file: its text, whether it can run, or both."""
    rel = label(card.section)
    path = _target(r, rel)
    if card.kind == "removed" and path.is_dir():
        raise Refusal(
            f"Refused: {rel} in remix '{r.name}' is a folder, so adopt won't remove it. "
            "Nothing was changed."
        )
    before = _state(path)
    mine = "" if before is None else _text(before[0])
    own = before is not None and sections.wording(mine) not in {text for text, _ in upstreams}
    if card.kind == "removed":
        return Change(path, before, None, _replaced(card, mine, "") if own else None)
    new = store.get(card.new_snapshot, r.skill)
    data, runs = (new / rel).read_bytes(), drift.executable(new, rel)
    replaces = None
    if before is not None:
        my_runs = drift.executable(r.folder, rel)
        if (sections.wording(mine), my_runs) in upstreams:
            pass  # nothing here is the person's: take upstream's file whole
        elif card.kind == "changed":  # keep the person's part where upstream changed the other
            old = store.get(card.old_snapshot, r.skill)
            if drift.executable(old, rel) == runs:
                runs = my_runs
            if own and (old / rel).read_bytes() == data:
                data = before[0]
            elif own:
                replaces = _replaced(card, mine, _text(data))
        else:
            replaces = _replaced(card, mine, _text(data), None if my_runs == runs else runs)
    return Change(path, before, (data, 0o755 if runs else 0o644), replaces)


def _heading_adoption(store: Store, r: Remix, card: UpdateCard, upstreams: set[str]) -> Change:
    """SKILL.md with the card's section as upstream has it now, or without it."""
    path = _target(r, SKILL_FILE)
    before = _state(path)
    data, mode = before or (b"", 0o644)
    mine = sections.split_text(_text(data))
    key = _remix_key(r, card, card.section)
    keys = [s.key for s in mine]
    if card.kind != "added" and key not in keys:
        replaced = {e.key for e in lineage.classify(r, store) if e.replaced}
        if key in replaced:
            raise Refusal(
                f"Refused: {key} in remix '{r.name}' looks like a heading you renamed or replaced "
                "with one of your own, so adopt can't tell which of your sections to change. Rule "
                "adapt and edit your section yourself, or put the heading back first. Nothing "
                "was changed."
            )
    was = mine[keys.index(key)].text if key in keys else None
    now = ""
    if card.kind == "removed":
        mine = [s for s in mine if s.key != key]
    else:
        upstream = [
            s
            for s in sections.split(store.get(card.new_snapshot, r.skill))
            if not s.key.startswith(sections.FILE_PREFIX)
        ]
        order = [s.key for s in upstream]
        now = upstream[order.index(card.section)].text
        adopted = Section(key, now)
        if was is not None:
            kept = sections.ending(was)
            if kept.count("\n") > 1:  # blank lines of the person's own keep the next heading apart
                adopted = replace(adopted, text=now[: len(now) - len(sections.ending(now))] + kept)
            mine[keys.index(key)] = adopted
        else:
            mine.insert(_place(r, card, order, keys), adopted)
    ended = [
        s if i == len(mine) - 1 or s.text.endswith("\n") else replace(s, text=s.text + "\n")
        for i, s in enumerate(mine)
    ]
    own = was is not None and sections.wording(was) not in upstreams
    after = sections.join(ended).encode("utf-8", "surrogateescape")
    return Change(
        path, before, (after, mode), _replaced(card, was, now) if was is not None and own else None
    )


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
    held = {e.key for e in lineage.classify(r, store) if e.status == "yours"} if mine else set()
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
