"""Bugs put in on purpose, to show the fuzzer would see one.

A quiet run is worth only as much as the fuzzer's aim. `scripts/fuzz --prove` puts each of these
in, one at a time, and plays until something new breaks. One that is never caught is a blind spot.
Several are here because the fuzzer once played hundreds of cases over them and said nothing.
"""

from collections.abc import Callable
from dataclasses import replace
from typing import Any, NoReturn

from compostskills import drift, files, manifest, remixes, rulings, sections, store
from compostskills.commands import add, install, lineage, remix, status
from compostskills.errors import OK, Refusal
from compostskills.sections import Section
from compostskills.tools import claude_code

PLANTED: dict[str, Callable[[], None]] = {}


def _plant(put_in: Callable[[], None]) -> Callable[[], None]:
    PLANTED[put_in.__name__] = put_in
    return put_in


def _heading_adoption(change: Callable[[Any, list[Section], int], list[Section]]) -> None:
    """Adopt leaves `change(card, the new SKILL.md's sections, where the card's is)` behind."""
    real = rulings._heading_adoption

    def adoption(kept: Any, r: Any, card: Any, found: Any) -> rulings.Change:
        done = real(kept, r, card, found)
        if done.after is None:
            return done
        parts = sections.split_text(done.after[0].decode("utf-8", "surrogateescape"))
        key = rulings._remix_key(r, card, card.section)
        at = next((i for i, s in enumerate(parts) if s.key == key), None)
        if at is None:
            return done
        text = sections.join(change(card, parts, at)).encode("utf-8", "surrogateescape")
        return replace(done, after=(text, done.after[1]))

    rulings._heading_adoption = adoption


def _refuse(*_: Any) -> NoReturn:
    raise Refusal("Refused: broken on purpose.")


# --- lost or damaged text ---------------------------------------------------------------------


@_plant
def adopt_replaces_your_text() -> None:
    """Adopt goes ahead over the person's own edit and says nothing (OLI-643)."""
    real = rulings._adoption
    rulings._adoption = lambda *a: replace(real(*a), replaces=None)


@_plant
def install_replaces_your_edit() -> None:
    """Install goes ahead over a copy the person changed by hand."""
    claude_code.ClaudeCode.edited = lambda self, folder: False  # type: ignore[method-assign]


@_plant
def adopt_takes_the_next_section_too() -> None:
    """Adopting a changed section also deletes the one after it, when it is upstream's."""

    def change(card: Any, parts: list[Section], at: int) -> list[Section]:
        goes = at + 1 if card.kind == "changed" else None
        return [s for i, s in enumerate(parts) if i != goes or "mine" in s.text]

    _heading_adoption(change)


@_plant
def no_undo() -> None:
    """A ruling whose record can't be saved leaves the remix changed."""
    real = rulings.rule
    rulings.rule = lambda *a, **k: (real(*a, **k)[0], lambda: None)


@_plant
def files_written_in_place() -> None:
    """A kill or a full disk part way through a write leaves an empty file."""

    def write(path: Any, data: bytes, mode: int | None = None) -> None:
        path = path.resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        path.chmod(mode or 0o644)

    for module in (rulings, manifest, files):
        module.replace_whole = write  # type: ignore[attr-defined]


@_plant
def snapshots_written_in_place() -> None:
    """A kill leaves half a snapshot, and every later status refuses to read it."""

    def keep(self: store.Store, folder: Any, skill: str | None = None) -> tuple[Any, bool]:
        sid = store.snapshot_id(folder)
        place = self._path(sid)
        if place.exists():
            self.get(sid, skill)
            return sid, False
        for rel, path in store.files(folder):
            (place / rel).parent.mkdir(parents=True, exist_ok=True)
            store.write_new(place / rel, store.read(folder, path))
            (place / rel).chmod(0o755 if store._executable(folder, path) else 0o644)
        return sid, True

    store.Store.keep = keep  # type: ignore[method-assign]


@_plant
def other_lines_dropped() -> None:
    """Saving drops the parts of pile.toml that aren't compostskills' own."""
    manifest._without_ours = lambda text: ""


# --- updates that go missing ------------------------------------------------------------------


@_plant
def advance_does_not_wait() -> None:
    """Advance moves the source on with cards still open."""
    real, compare = rulings.advance, drift.compare_pending

    def advance(*a: Any) -> None:
        drift.compare_pending = lambda *b: ([], *compare(*b)[1:])
        try:
            real(*a)
        finally:
            drift.compare_pending = compare

    rulings.advance = advance


@_plant
def removals_not_shown() -> None:
    """A section upstream removed gets no card."""
    real = drift.cards_for_remix
    drift.cards_for_remix = lambda *a: [c for c in real(*a) if c.kind != "removed"]


@_plant
def a_note_hides_the_cards() -> None:
    """When a source has a note, its cards are left out."""
    real = drift.compare_pending

    def compare(*a: Any) -> Any:
        cards, notes, nothing = real(*a)
        return [] if notes else cards, notes, nothing

    drift.compare_pending = compare


@_plant
def added_section_at_the_top() -> None:
    """Adopting a new section always puts it first."""
    rulings._place = lambda *a: 0


@_plant
def changed_section_at_the_end() -> None:
    """Adopting a changed section moves it to the end."""

    def change(card: Any, parts: list[Section], at: int) -> list[Section]:
        moved = [*parts[:at], *parts[at + 1 :], parts[at]]
        return moved if card.kind == "changed" else parts

    _heading_adoption(change)


@_plant
def removal_only_said() -> None:
    """Adopting a removal says the section is gone and leaves it there."""
    real = rulings._heading_adoption

    def adoption(kept: Any, r: Any, card: Any, found: Any) -> rulings.Change:
        done = real(kept, r, card, found)
        gone = card.kind == "removed"
        return replace(done, after=done.before, replaces=None) if gone else done

    rulings._heading_adoption = adoption


@_plant
def adopt_always_stops() -> None:
    """Adopt calls every section the person's own."""
    real = rulings._heading_adoption

    def adoption(*a: Any) -> rulings.Change:
        done = real(*a)
        return replace(done, replaces=done.replaces or "yours")

    rulings._heading_adoption = adoption


@_plant
def one_ruling_for_good() -> None:
    """A section ruled on once counts as ruled whatever upstream changes later."""
    rulings.ruling_for = lambda found, card: next(
        (r for r in found if (r.remix, r.section) == (card.remix, card.section)), None
    )


# --- commands that stopped working ------------------------------------------------------------


@_plant
def status_refuses() -> None:
    status.run = _refuse


@_plant
def lineage_refuses() -> None:
    lineage.run = _refuse


@_plant
def install_refuses() -> None:
    install.run = _refuse


@_plant
def remix_refuses() -> None:
    remix.run = _refuse


@_plant
def remix_not_recorded() -> None:
    """Remix says it worked and never saves its record."""

    def run(args: Any, ctx: Any) -> int:
        kept = store.Store(ctx.home)
        remixes.create(manifest.open(ctx), kept, ctx.home, args.skill, args.name)
        return OK

    remix.run = run


@_plant
def link_refuses() -> None:
    """Add can bring in a repo's skills, but never a copy the person already has."""
    real = add.run
    add.run = lambda args, ctx: (_refuse if args.link else real)(args, ctx)


@_plant
def replace_ignored() -> None:
    """Adopt stops at the person's text even when told to replace it."""
    real = rulings.rule
    rulings.rule = lambda *a, replace_mine=False, **k: real(*a, **k)
