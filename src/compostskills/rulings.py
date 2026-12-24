"""Rulings: what the person decided about each update card, and moving a source on.

Each ruling is a `[[compostskills.ruling]]` record, appended and never changed. A card is open
until a ruling names its remix, section, kind and both snapshots, and that ruling holds only until
the source moves on: upstream can undo a change and make it again, and the second time is a new
card between the same two snapshots. Cards are never stored: they are worked out again from the
source's pending version (`drift.compare_pending`) whenever they are needed. Adopt changes the
remix folder; adapt and ignore leave it to the person. Adopt stops before it replaces text of the
person's own, unless told to, and then keeps a snapshot of the remix first, named by the ruling.
Once every card is ruled, `advance` moves the source to its pending version.
"""

import stat
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from itertools import takewhile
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
    # `_round` when it was made; None on a ruling saved by 0.5.0 or before.
    round: int | None = None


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
        round=item.get("round"),  # one that makes no sense matches no round: asked again
    )


def all(m: Manifest) -> list[RulingRecord]:  # noqa: A001 - like sources.all and remixes.all
    return [_from(m, item) for item in m.items(TABLE)]


def _versions(m: Manifest, r: Remix) -> list[SnapshotId]:
    """The versions of `r`'s skill its source has been at, oldest first; `advance` adds one each
    time the skill moved, so an earlier one comes again when upstream went back to it."""
    return [x.id for x in snapshots.for_source(m, r.source) if x.skill == r.skill]


def _round(m: Manifest, r: Remix) -> int:
    """A number that grows each time `r`'s source moves on, so unlike a snapshot or an upstream
    version it never comes back. The skill's versions count too: compostskills 0.5.0 or before, on
    the same manifest, adds nothing to `moves` but does record a version when the skill moved."""
    return sources.get(m, r.source).moves + len(_versions(m, r))


def standing(ctx: Context, m: Manifest) -> list[RulingRecord]:
    """The rulings made since their remix's source last moved on: the ones that can still answer
    a card.

    One saved before rulings had a round is from an earlier one once the source has counted a
    move. Until then it stands unless the skill has been back to the version it was made on, when
    nothing says which time it was for: the person is then asked once more.
    """
    recorded = {s.name: s.moves for s in sources.all(m)}
    now = {
        r.name: (_round(m, r), recorded[r.source], _versions(m, r))
        for r in remixes.all(m, ctx.home)
        if r.source in recorded
    }

    def stands(x: RulingRecord) -> bool:
        current, moves, versions = now[x.remix]
        if x.round is not None:
            return x.round == current
        return moves == 0 and versions.count(x.old_snapshot) == 1

    return [x for x in all(m) if x.remix in now and stands(x)]


def _latest(m: Manifest, r: Remix, card: UpdateCard) -> list[RulingRecord]:
    """`r`'s rulings, newest first, back to the first one that is surely from before its source
    last moved on. Unlike `standing`, it keeps one that may be from either side."""
    now = (None, _round(m, r))
    return list(
        takewhile(
            lambda x: x.old_snapshot == card.old_snapshot and x.round in now,
            (x for x in reversed(all(m)) if x.remix == r.name),
        )
    )


def ruling_for(found: list[RulingRecord], card: UpdateCard) -> RulingRecord | None:
    """The ruling on `card`, if there is one, from the `standing` rulings in `found`.

    Only the last ruling on the section counts: upstream may have gone from one change to another
    and back with no move on, and the remix followed the later ruling.
    """
    on_section = [
        r
        for r in found
        if (r.remix, r.section, r.old_snapshot) == (card.remix, card.section, card.old_snapshot)
    ]
    if not on_section:
        return None
    last = on_section[-1]
    return last if (last.kind, last.new_snapshot) == (card.kind, card.new_snapshot) else None


def _cards(ctx: Context, m: Manifest, store: Store, source: str) -> list[UpdateCard] | None:
    """Every card for `source`'s pending version, ruled or not; None with no pending version."""
    sources.get(m, source)  # refuses a source that is not recorded
    p = pending.get(m, source)
    if p is None:
        return None
    return drift.compare_pending(ctx, m, store, p)[0]


def open_cards(ctx: Context, m: Manifest, store: Store, source: str) -> list[UpdateCard]:
    """The cards for `source`'s pending version that have no ruling yet."""
    found = standing(ctx, m)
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
    found = standing(ctx, m)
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
    change = (
        _adoption(store, r, card, _met(store, r, card, all(m)), _latest(m, r, card))
        if ruling == "adopt"
        else None
    )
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
        round=_round(m, r),
    )
    m.append(TABLE, asdict(record))  # in memory only: a failure below leaves nothing saved
    if change is None:
        return record, _nothing
    undo = change.put_back if kept is None else _undo_replace(store, r, change, kept, stored)
    try:
        change.make()
    except BaseException:
        undo()
        raise
    return record, undo


def _would_replace(r: Remix, card: UpdateCard, change: "Change") -> Refusal:
    what = "take it out" if card.kind == "removed" else "replace it"
    return Refusal(
        f"Refused: remix '{r.name}' has your own version of {label(card.section)}, and adopt "
        f"would {what}. Nothing was changed.\n{change.replaces}\n"
        "To take upstream's version anyway, run the same command with --replace: compostskills "
        "keeps a snapshot of your remix first. To keep yours, rule adapt, then work in what you "
        "want from upstream."
    )


def _undo_replace(store: Store, r: Remix, change: "Change", kept: SnapshotId, stored: bool) -> Undo:
    """Put the remix back, then drop the snapshot kept for it, if this ruling stored it. When the
    remix can't be put back, the snapshot stays and the person is told where it is."""
    folder = store.get(kept, r.skill)

    def undo() -> None:
        try:
            change.put_back()
        except OSError as error:
            raise Refusal(
                f"The ruling could not be saved, and remix '{r.name}' could not be put back as "
                f"it was: {error.strerror or error}. A snapshot of it as it was is at {folder}."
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

    def make(self) -> None:
        _put(self.path, self.after)

    def put_back(self) -> None:
        """Undo `make`, however far it got; a file it never reached isn't written."""
        if _state(self.path) != self.before:
            _put(self.path, self.before)


def _put(path: Path, state: tuple[bytes, int] | None) -> None:
    if state is None:
        path.unlink(missing_ok=True)
    else:
        replace_whole(path, *state)


def _state(path: Path) -> tuple[bytes, int] | None:
    return (path.read_bytes(), stat.S_IMODE(path.stat().st_mode)) if path.exists() else None


def _text(data: bytes) -> str:
    return data.decode("utf-8", "surrogateescape")


def _met(store: Store, r: Remix, card: UpdateCard, found: list[RulingRecord]) -> list[Path]:
    """The upstream versions this remix has met: the card's two and those of its earlier rulings.

    Text a remix holds from any of them is upstream's, not the person's own, such as a section
    adopted before the source moved on, or kept by ignoring a change. A damaged version is left
    out, so text only it could vouch for counts as the person's own.
    """
    ids = [card.old_snapshot, card.new_snapshot]
    ids += [s for x in found if x.remix == r.name for s in (x.old_snapshot, x.new_snapshot)]
    folders: list[Path] = []
    for sid in dict.fromkeys(ids):
        try:
            folders.append(store.get(sid, r.skill))
        except DamagedSnapshot:
            continue
    return folders


def _replaced(card: UpdateCard, mine: str, after: str, now_runs: bool | None = None) -> str:
    """The person's own text of the card's section against what adopt would leave there."""
    name = label(card.section)
    return drift.diff(f"{name} in your remix", f"{name} after adopt", mine, after, now_runs)


def _adoption(
    store: Store, r: Remix, card: UpdateCard, met: list[Path], latest: list[RulingRecord]
) -> Change:
    """What makes the remix match upstream's new version of the card's section. `met` and `latest`
    are what `_met` and `_latest` give for the card."""
    if card.section.startswith(sections.FILE_PREFIX):
        return _file_adoption(store, r, card, met, latest)
    return _heading_adoption(store, r, card, met)


def _file_wording(data: bytes) -> str:
    """What a file says; one that isn't text is compared byte for byte."""
    text = _text(data)
    return sections.wording(text) if sections.is_text(text) else text


def _file(folder: Path, rel: str) -> tuple[bytes, bool]:
    """What a file holds, and whether it can run."""
    return (folder / rel).read_bytes(), drift.executable(folder, rel)


def _file_adoption(
    store: Store, r: Remix, card: UpdateCard, met: list[Path], latest: list[RulingRecord]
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
    mine = "" if before is None else _file_wording(before[0])
    said = {_file_wording(_file(v, rel)[0]) for v in met if (v / rel).is_file()}
    own = mine.strip() != "" and mine not in said
    if card.kind == "removed":
        return Change(path, before, None, _replaced(card, mine, "") if own else None)
    data, runs = _file(store.get(card.new_snapshot, r.skill), rel)
    if before is None:
        return Change(path, None, (data, 0o755 if runs else 0o644), None)
    now, my_runs = _file(r.folder, rel)
    untouched = _as_taken(store, r, card, latest) == (now, my_runs)
    if card.kind == "changed" and not untouched:  # what upstream left alone stays as it is
        old, ran = _file(store.get(card.old_snapshot, r.skill), rel)
        if old == data:
            data, own = now, False
        if ran == runs:
            runs = my_runs
    now_runs = None if my_runs == runs else runs
    if card.kind == "added" and not untouched and now_runs is not None:
        own = True  # the file is new upstream, so whether it can run was the person's choice
    mode = before[1] if now_runs is None else 0o755 if runs else 0o644
    replaces = _replaced(card, mine, _file_wording(data), now_runs) if own else None
    return Change(path, before, (data, mode), replaces)


def _as_taken(
    store: Store, r: Remix, card: UpdateCard, latest: list[RulingRecord]
) -> tuple[bytes, bool] | None:
    """The card's file as upstream had it when the person last adopted or adapted it, if the source
    hasn't moved on since. A remix that holds just that took it from there."""
    rel = label(card.section)
    taken = [x.new_snapshot for x in latest if x.ruling != "ignore" and x.section == card.section]
    try:
        then = store.get(taken[0], r.skill) if taken else None
    except DamagedSnapshot:
        return None
    return _file(then, rel) if then is not None and (then / rel).is_file() else None


def _heading_adoption(store: Store, r: Remix, card: UpdateCard, met: list[Path]) -> Change:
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
    said = {
        sections.wording(s.text)
        for version in met
        for s in sections.split(version)
        # Adopting a heading above it can give upstream's own section a new key, as an added one.
        if s.key == card.section or card.kind == "added"
    }
    words = sections.wording(was or "")
    own = words.strip() != "" and words not in said
    after = sections.join(ended).encode("utf-8", "surrogateescape")
    replaces = _replaced(card, words, sections.wording(now)) if own else None
    return Change(path, before, (after, mode), replaces)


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
    found = standing(ctx, m)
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
    sources.move_on(m, src.name, p.version)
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
