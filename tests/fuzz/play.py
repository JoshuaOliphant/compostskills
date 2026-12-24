"""Play one case and hold compostskills to what it promises after every command.

A case is plain data, so it reads as a list of steps, shrinks to its smallest form and can be
pasted into an issue:

    {"skill": {"SKILL.md": [["# Steps\\n", "@\\n"], false]}, "steps": [["edit", 0, [...]], ...]}

A file is its lines and whether it can run. "@" in a line becomes a word used nowhere else (`up1x`
upstream, `mine2x` from the person, `hand3x` on an installed copy), which is how a lost line is
noticed and named.
Numbers pick from what is there at that point, wrapping around, so any list of steps is playable.

Steps: `upstream` (edits make a new version), `back` (an earlier version is the newest again),
`edit` and `edit_installed` (the person works on a remix, or on an installed one), and the
commands `status`, `rule`, `advance`, `remix`, `link`, `install`, `lineage`; `settle` rules on
every card left and moves the source on. Three wrap another:
`twice` (the same command again), `cut` (a fault part way) and `during` (a second command starts
in the middle of the first).
"""

import contextlib
import json
import re
import shutil
import tomllib
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from compostskills import sections
from compostskills.errors import OK, PARTIAL, REFUSED
from tests.fuzz.world import (
    BY_HAND,
    REPO,
    Fault,
    Ran,
    Tree,
    World,
    clashes,
    read_tree,
    words_in,
    write_tree,
)

Case = dict[str, Any]
SKILL = "SKILL.md"
NAME = "x"  # the one skill upstream has
OTHERS = '# mine: a note above\n[[source]]\nname = "theirs"\nrepo = "o/r"\n\n[tail]\n'
RECORDS = ("source", "snapshot", "remix", "install", "ruling")


class Broken(Exception):
    """A promise compostskills didn't keep. `signature` is the same each time it breaks this way."""

    def __init__(self, promise: str, where: str, detail: str) -> None:
        super().__init__(f"{promise}: {where}\n{detail}")
        self.signature = f"{promise}: {where}"
        self.detail = detail


@dataclass
class Photo:
    """Everything a command could change, as it is now."""

    remixes: dict[str, Tree]
    installed: dict[str, Tree]
    snapshots: dict[str, Tree]
    manifest: bytes
    outside: Tree  # what sits beside the folders compostskills writes to

    def mine(self) -> set[bytes]:
        return words_in(*self.remixes.values())


@dataclass
class Player:
    world: World
    note: Callable[[str], None] = lambda _: None
    at: int = 0  # the version the source is recorded at
    pending: int | None = None  # the version the last status compared against
    held: Tree = field(default_factory=dict)  # the skill's newest snapshot the source records
    cards: list[dict[str, Any]] = field(default_factory=list)
    names: list[str] = field(default_factory=list)
    untouched: dict[str, bool] = field(default_factory=dict)  # remixes only adopt has changed
    ruled: set[tuple[str, str, str]] = field(default_factory=set)  # since the source last moved on
    in_order: bool = True  # every card of this version was ruled in the order status lists them
    words: int = 0

    # --- the person's files -------------------------------------------------------------------

    def _fill(self, lines: list[str], who: str) -> bytes:
        said = []
        for line in lines:
            while "@" in line:
                self.words += 1
                line = line.replace("@", f"{who}{self.words}x", 1)
            said.append(line)
        return "".join(said).encode("utf-8", "surrogateescape")

    def _edited(self, tree: Tree, edits: list[Any], who: str) -> Tree:
        tree = dict(tree)
        for what, rel, *rest in edits:
            if what == "file":
                if not clashes(tree, rel):
                    tree[rel] = (self._fill(rest[0], who), rest[1])
                continue
            if rel not in tree:
                continue
            data, runs = tree[rel]
            if what == "drop":
                del tree[rel]
            elif what == "runs":
                tree[rel] = (data, not runs)
            else:
                lines = data.splitlines(keepends=True) if b"\n" in data else [data]
                # Counted from the end, so 0, the likeliest number, isn't the frontmatter's top.
                places = len(lines) + (what == "add")
                i = places - 1 - rest[0] % places
                new = [] if what == "cut" else [self._fill([rest[1]], who)]
                lines[i : i + (what != "add")] = new
                tree[rel] = (b"".join(lines), runs)
        return tree

    def _folder(self, name: str) -> Path:
        return self.world.home / "remixes" / name

    @property
    def _tool(self) -> Path:
        return self.world.root / "home" / ".claude" / "skills"

    @staticmethod
    def _rewrite(folder: Path, tree: Tree) -> None:
        shutil.rmtree(folder)
        folder.mkdir()
        write_tree(folder, tree)

    def photo(self) -> Photo:
        def each(parent: Path) -> dict[str, Tree]:
            if not parent.is_dir():
                return {}
            return {p.name: read_tree(p) for p in parent.iterdir() if p.is_dir()}

        def shown(found: dict[str, Tree]) -> dict[str, Tree]:
            return {name: tree for name, tree in found.items() if not name.startswith(".")}

        manifest = self.world.home / "pile.toml"
        outside = {
            str(p.relative_to(self.world.root)): (b"", False)
            for parent in (self.world.root, self.world.root / "home")
            for p in parent.iterdir()
        }
        return Photo(
            remixes=shown(each(self.world.home / "remixes")),
            installed=shown(each(self._tool)),
            snapshots=shown(each(self.world.home / "snapshots")),
            manifest=manifest.read_bytes() if manifest.exists() else b"",
            outside=outside,
        )

    # --- commands, and what every one of them promises ----------------------------------------

    def command(self, kind: str, *argv: str, writes: str | None = None, **how: Any) -> Ran:
        """Run a command and check it. `writes` names the one remix it may change."""
        before = self.photo()
        ran = self.world.run(*argv, **how)
        after = self.photo()
        said = ran.err.splitlines()[:1] or ran.out.splitlines()[:1]
        fault = how.get("fault")
        self.note(
            f"$ compostskills {json.dumps(argv)[1:-1]}"
            + (f"  [{fault[0]} at file operation {fault[1]}]" if fault else "")
            + f"\n  -> {ran.trace.splitlines()[-1] if ran.trace else ran.code} {said}"
        )
        cut = f", {fault[0]}" if fault else ""
        if ran.crash:
            raise Broken("no crash", ran.crash, ran.trace)
        if ran.code not in (OK, REFUSED, PARTIAL, None):
            raise Broken("known exit codes", kind, f"exit code {ran.code}")
        self._keeps_text(kind + cut, before, after, killed=ran.code is None and bool(fault))
        self._keeps_snapshots(kind + cut, before, after)
        for name, was in before.remixes.items():
            if after.remixes.get(name) != was and name != writes:
                raise Broken("only adopt changes a remix", kind + cut, _changes(was, after, name))
        if ran.code == REFUSED or (ran.trace == "stopped" and after.manifest == before.manifest):
            self._changed_nothing(kind + cut, before, after, ran)
        self._manifest_reads(kind + cut, before, after)
        new = set(after.outside) - set(before.outside) - {"home/.claude", "home/.compostskills"}
        if new:
            raise Broken("writes only in its own folders", kind + cut, f"new: {sorted(new)}")
        return ran

    def _keeps_text(self, where: str, before: Photo, after: Photo, *, killed: bool) -> None:
        kept = words_in(*after.remixes.values(), *after.snapshots.values())
        if gone := before.mine() - kept:
            raise Broken("no text of the person's is lost", where, f"gone: {_named(gone)}")
        places = [*after.installed.values(), *after.snapshots.values()]
        if killed:  # what was being swapped out sits in a hidden folder beside its place
            places.append(read_tree(self.world.root / "home"))
        by_hand = words_in(*before.installed.values(), who=BY_HAND)
        if gone := by_hand - words_in(*places, who=BY_HAND):
            raise Broken("no installed edit is lost", where, f"gone: {_named(gone)}")

    @staticmethod
    def _keeps_snapshots(where: str, before: Photo, after: Photo) -> None:
        for sid, was in before.snapshots.items():
            if after.snapshots.get(sid) != was:
                what = "is gone" if sid not in after.snapshots else "changed"
                raise Broken("a snapshot never changes", where, f"snapshot {sid} {what}")

    @staticmethod
    def _changed_nothing(where: str, before: Photo, after: Photo, ran: Ran) -> None:
        parts = ["remixes", "installed"]
        if not where.startswith("install"):  # it may have kept the folder it was about to replace
            parts.append("manifest")
        if not where.startswith(("install", "status")):  # status may have kept upstream's version
            parts.append("snapshots")
        for part in parts:
            if getattr(before, part) != getattr(after, part):
                raise Broken(
                    "a refused command changes nothing", f"{where} changed {part}", ran.err
                )

    @staticmethod
    def _manifest_reads(where: str, before: Photo, after: Photo) -> None:
        try:
            tomllib.loads(after.manifest.decode("utf-8"))
        except (UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
            raise Broken("the manifest stays readable", where, str(error)) from error
        if before.manifest.startswith(OTHERS.encode()) != after.manifest.startswith(
            OTHERS.encode()
        ):
            raise Broken("other people's lines in the manifest stay", where, "they changed")
        was, now = _records(before.manifest), _records(after.manifest)
        if lost := {t: was[t] - now[t] for t in RECORDS if was[t] - now[t]}:
            raise Broken("no record is lost", where, str(lost))

    # --- each step ----------------------------------------------------------------------------

    def play(self, case: Case) -> None:
        skill: Tree = {}
        for rel, (lines, runs) in case["skill"].items():
            if not clashes(skill, rel):
                skill[rel] = (self._fill(lines, "up"), runs)
        skill.setdefault(SKILL, (b"# Steps\n", False))
        self.world.publish({NAME: skill})
        if case.get("shared_manifest"):
            self.world.home.mkdir()
            (self.world.home / "pile.toml").write_text(OTHERS)
        if (ran := self.command("add", "add", REPO)).code != OK:
            raise Broken("a skill can be brought in", "add", ran.err)
        self.held = skill
        self.step(["remix"])
        for step in case["steps"]:
            self.step(step)
        self.finish()

    def step(self, step: list[Any], **how: Any) -> Ran | None:
        kind, *args = step
        return getattr(self, f"do_{kind}")(*args, **how)

    def do_upstream(self, edits: list[Any]) -> None:
        self.world.publish({NAME: self._edited(self.world.skills[NAME], edits, "up")})
        self.note(f"upstream is now at version {self.world.now}")

    def do_back(self, which: int) -> None:
        self.world.go_back(which)
        self.note(f"upstream went back to version {self.world.now}")

    def _remix(self, which: int) -> str | None:
        return self.names[which % len(self.names)] if self.names else None

    def do_edit(self, which: int, edits: list[Any]) -> None:
        name = self._remix(which)
        if name is None or not self._folder(name).is_dir():
            return
        was = read_tree(self._folder(name))
        now = self._edited(was, edits, "mine")
        self._rewrite(self._folder(name), now)
        self.untouched[name] = self.untouched[name] and now == was
        self.note(f"the person edited {name}")

    def do_edit_installed(self, which: int, edits: list[Any]) -> None:
        name = self._remix(which)
        if name is not None and (folder := self._tool / name).is_dir():
            self._rewrite(folder, self._edited(read_tree(folder), edits, "hand"))
            self.note(f"the person edited the installed {name}")

    def do_remix(self, **how: Any) -> Ran:
        name = f"r{len(self.names)}"
        ran = self.command("remix", "remix", NAME, "--as", name, **how)
        self._made(name, self.held, untouched=True)
        return ran

    def do_link(self, edits: list[Any], **how: Any) -> Ran:
        name = f"r{len(self.names)}"
        copy = self._edited(self.world.versions[self.at][1][NAME], edits, "mine")
        folder = self.world.root / "work" / f"copy{len(list((self.world.root / 'work').iterdir()))}"
        folder.mkdir()
        write_tree(folder, copy)
        origin = f"{REPO}/skills/{NAME}"
        ran = self.command(
            "link", "add", "--path", str(folder), "--from", origin, "--as", name, **how
        )
        if read_tree(folder) != copy:
            raise Broken("link leaves the person's folder alone", "link", str(folder))
        if ran.code == OK:
            self.pending, self.cards = None, []
        self._made(name, copy, untouched=False)
        return ran

    def _made(self, name: str, tree: Tree, *, untouched: bool) -> None:
        if name not in _records(self.photo().manifest)["remix"]:
            shutil.rmtree(self._folder(name), ignore_errors=True)  # cut part way: try again later
            return
        self.names.append(name)
        self.untouched[name] = untouched
        if read_tree(self._folder(name)) != tree:
            raise Broken("a new remix holds what it was made from", name, "it differs")

    def do_status(self, **how: Any) -> Ran:
        ran = self.command("status", "status", "--json", **how)
        if ran.code != OK:
            if ran.code is None:  # cut part way: what is pending is whatever got saved
                self._recall_pending()
            return ran
        # An install that replaced a folder records it as a local source of its own.
        [source] = [s for s in json.loads(ran.out)["sources"] if s["source"] == REPO]
        self.pending = self.world.now if source["state"] == "changed" else None
        self.cards = [c for c in source["cards"] if c["ruling"] is None]
        for c in source["cards"]:
            if c["ruling"] is not None and _card(c) not in self.ruled:
                raise Broken("every change gets a ruling of its own", "status", f"ruled: {c}")
        self.in_order = self.in_order or len(self.cards) == len(source["cards"])
        if source["state"] == "changed":
            self._shows_every_change(source)
        elif self.world.versions[self.world.now][0] != self.world.versions[self.at][0]:
            raise Broken("no upstream change is dropped", "status", f"state {source['state']}")
        self.command("status", "status")  # as a person reads it
        return ran

    def _recall_pending(self) -> None:
        found = tomllib.loads(self.photo().manifest.decode()).get("compostskills", {})
        versions = [v for v, _ in self.world.versions]
        saved = [p["version"] for p in found.get("pending", [])]
        self.pending = versions.index(saved[0]) if saved else None
        self.cards = []

    def _lineage(self, name: str) -> list[Any]:
        ours = tomllib.loads(self.photo().manifest.decode())["compostskills"]
        return next(r.get("lineage", []) for r in ours["remix"] if r["name"] == name)

    def _shows_every_change(self, source: dict[str, Any]) -> None:
        """Every line that came or went upstream is in a card of each remix, or a note says so."""
        old, new = self.held, self.world.skills[NAME]
        if source["notes"] or SKILL not in new:
            return
        changed = _upstreams_words(old) ^ _upstreams_words(new)
        for name in self.names:
            diffs = [c["diff"] for c in source["cards"] if c["remix"] == name]
            shown = {w for w in changed if any(w in d for d in diffs)}
            if changed - shown and not any("They are not text" in d for d in diffs):
                raise Broken(
                    "no upstream change is dropped",
                    "status" if self._lineage(name) else "a remix with no lineage",
                    f"not shown: {changed - shown}",
                )

    def do_lineage(self, which: int, **how: Any) -> Ran | None:
        name = self._remix(which)
        return None if name is None else self.command("lineage", "lineage", name, **how)

    def do_install(self, which: int, replace: bool, **how: Any) -> Ran | None:
        name = self._remix(which)
        if name is None:
            return None
        argv = ["install", name, "--tool", "claude-code", *(["--replace"] if replace else [])]
        ran = self.command("install", *argv, **how)
        if ran.code == OK:
            now, want = read_tree(self._tool / name), read_tree(self._folder(name))
            for tree in (now, want):
                tree.pop("NOTICE", None)
                tree.pop(".compostskills.json", None)
            if now != want:
                raise Broken("install writes the remix as it is", "install", "they differ")
        return ran

    def do_rule(self, which: int, ruling: str, replace: bool, **how: Any) -> Ran | None:
        if not self.cards:
            return None
        card = self.cards[which % len(self.cards)]
        name, section = card["remix"], card["section"]
        self.in_order = self.in_order and card is self.cards[0]
        before = self.photo()
        extra = ["--replace"] if replace else []
        adopt = ruling == "adopt"
        argv = ["rule", "--note", "n", *extra, "--", name, section, ruling]
        ran = self.command("rule", *argv, writes=name if adopt else None, **how)
        after = self.photo()
        where = f"{card['kind']} {'file' if section.startswith('file:') else 'section'}"
        logged = _records(after.manifest)["ruling"] - _records(before.manifest)["ruling"]
        if logged:
            self.cards.remove(card)
            self.ruled.add(_card(card))
            self.untouched[name] = self.untouched[name] and adopt
        elif ran.code == OK:
            raise Broken("a ruling is logged", where, "it isn't in the manifest")
        if ran.code == REFUSED and self.untouched[name] and "fault" not in how:
            order = (
                f"{where}, cards ruled in order{self._odd()}"
                if self.in_order
                else "cards ruled out of order"
            )
            raise Broken("no stop when nothing of theirs would go", order, ran.err)
        if ran.code == OK and adopt:
            self._adopted(card, where, before.remixes[name], after, replace)
        return ran

    def _adopted(
        self, card: dict[str, Any], where: str, was: Tree, after: Photo, replace: bool
    ) -> None:
        now, section = after.remixes[card["remix"]], card["section"]
        rel = section.removeprefix("file:") if section.startswith("file:") else SKILL
        for other in (set(was) | set(now)) - {rel}:
            if was.get(other) != now.get(other):
                raise Broken("adopt changes only the card's section", where, f"{other} changed")
        gone = _chunks(was, rel) - _chunks(now, rel)
        text = _said(now.get(rel, (b"", False))[0])
        upstreams = {
            _said(c) for _, skills in self.world.versions for c in _chunks(skills[NAME], rel)
        }
        theirs = [
            c for c in gone if _said(c) and _said(c) not in upstreams and _said(c) not in text
        ]
        if theirs and not replace:
            raise Broken("adopt stops before it replaces their text", where, f"replaced {theirs}")
        if theirs and was not in after.snapshots.values():
            raise Broken("--replace keeps the remix first", where, "no snapshot holds it")
        assert self.pending is not None
        new = self.world.versions[self.pending][1][NAME]
        if card["kind"] == "removed" and rel != SKILL and rel in now:
            raise Broken("adopt does what it says", where, f"{rel} is still there")

        def keyed(tree: Tree) -> dict[str, bytes]:
            return {k: _said(c) for k, c in _keyed(tree, rel)}

        if card["kind"] != "removed":
            want = keyed(new)[section]
            old = keyed(self.held).get(section)
            whole = want in [_said(c) for c in _chunks(now, rel)] or want in text
            if want != old and not whole:
                raise Broken("adopt does what it says", where, f"{want!r} isn't in the remix")

    def _odd(self) -> str:
        """Whether some version upstream isn't written the way skills are: frontmatter that comes
        or goes, or a fence. A heading can stop being one there as the text above it changes."""
        texts = [skills[NAME].get(SKILL, (b"", False))[0] for _, skills in self.world.versions]
        rest = [t.removeprefix(b"---\nname: x\n---\n") for t in texts]
        tops = {t == r for t, r in zip(texts, rest, strict=True)}
        plain = len(tops) == 1 and not any(re.search(rb"```|~~~|---|\r", r) for r in rest)
        return "" if plain else ", odd text"

    def do_advance(self, **how: Any) -> Ran:
        before, waiting = self.pending, list(self.cards)
        ran = self.command("advance", "advance", REPO, **how)
        if ran.code == OK and waiting:
            raise Broken("advance waits for every ruling", "advance", f"unruled: {waiting[0]}")
        recorded = tomllib.loads(self.photo().manifest.decode())["compostskills"]["source"][0]
        if before is not None and recorded["version"] == self.world.versions[before][0]:
            self._moved_to(before)
        elif ran.code == OK:
            raise Broken("advance moves the source on", "advance", str(recorded))
        return ran

    def _moved_to(self, version: int) -> None:
        self.at, self.pending, self.cards, self.ruled = version, None, [], set()
        want = self.world.versions[version][1][NAME]
        if SKILL not in want:  # the skill is gone upstream, so there was nothing to adopt
            return
        self.held, in_order = want, self.in_order
        self.in_order = True
        for name in self.names:
            now = read_tree(self._folder(name))
            if self.untouched[name] and _plain(now) != _plain(want):
                raise Broken(
                    "adopting every card gives upstream's version",
                    "a remix with no lineage"
                    if not self._lineage(name)
                    else f"cards ruled in order{self._odd()}"
                    if in_order
                    else "cards ruled out of order",
                    _differences(want, now),
                )

    def do_settle(self, ruling: str) -> None:
        """Rule on every card that is left, adapting where `ruling` is refused, and move on."""
        if self.pending is None:
            return
        while self.cards:
            ran = self.do_rule(0, ruling, True)
            if ran is not None and ran.code != OK:
                ran = self.do_rule(0, "adapt", False)
            if ran is None or ran.code != OK:
                raise Broken(
                    "a person can always rule and move on", "adapt", ran.err if ran else ""
                )
        if (ran := self.do_advance()).code != OK:
            raise Broken("a person can always rule and move on", "advance", ran.err)

    # --- steps that wrap another --------------------------------------------------------------

    def do_twice(self, step: list[Any]) -> None:
        first = self.step(step)
        between = self.photo()
        second = self.step(step)
        if first is None or second is None or step[0] not in ("status", "lineage"):
            return  # the second time it is about something else, or refused: checked as any other
        if (first.code, first.out) != (second.code, second.out) or between != self.photo():
            raise Broken("the same command twice changes nothing", step[0], second.out)

    def do_cut(self, fault: Fault, at: int, step: list[Any]) -> None:
        self.step(step, fault=(fault, at))

    def do_during(self, at: int, first: list[Any], second: list[Any]) -> None:
        """`second` starts and ends in the middle of `first`: both say it worked, so both count."""
        found: dict[str, Any] = {}

        def between() -> None:
            before = _records(self.photo().manifest)
            argv = self._argv(second)
            if argv is not None:
                ran = self.world.run(*argv)
                now = _records(self.photo().manifest)
                found.update(code=ran.code, new={t: now[t] - before[t] for t in RECORDS})

        argv = self._argv(first)
        if argv is None:
            return
        ran = self.world.run(*argv, during=(at, between))
        self.note(f"two at once: {argv} with {self._argv(second)} in the middle")
        if ran.crash:
            raise Broken("no crash", ran.crash, ran.trace)
        now = _records(self.photo().manifest)
        lost = {t: new - now[t] for t, new in found.get("new", {}).items() if new - now[t]}
        if ran.code == OK and found.get("code") == OK and lost:
            raise Broken("two commands at once both count", first[0], f"lost: {lost}")
        raise Done  # what is left is two half-known commands: later steps would prove nothing

    def _argv(self, step: list[Any]) -> list[str] | None:
        kind, *args = step
        if kind == "remix":
            return ["remix", NAME, "--as", f"extra{len(self.names)}{'ab'[args == []]}"]
        if kind == "rule" and self.cards:
            card = self.cards[args[0] % len(self.cards)]
            return ["rule", "--note", "n", "--", card["remix"], card["section"], args[1]]
        if kind == "status":
            return ["status"]
        if kind == "install" and self.names:
            name = self.names[args[0] % len(self.names)]
            return ["install", name, "--tool", "claude-code"]
        return None

    # --- the end ------------------------------------------------------------------------------

    def finish(self) -> None:
        """Whatever happened, the person can always see where they are and move on."""
        self.do_status()
        for i in range(len(self.names)):
            self.do_lineage(i)
        if self.pending is None:
            return
        self.do_settle("adapt")
        self.do_status()
        if self.pending is not None:
            raise Broken("a source moved on is up to date", "status", "it still shows changes")


class Done(Exception):
    """The case has shown what it can."""


def play(case: Case, root: Path, *, git: bool = False, note: Callable[[str], None] | None = None):
    """Play `case` in the empty folder `root`; raises Broken at the first promise not kept."""
    player = Player(World(root, git=git), note or (lambda _: None))
    with contextlib.suppress(Done):
        player.play(case)


# --- reading files and records --------------------------------------------------------------


def _records(manifest: bytes) -> dict[str, set[str]]:
    """What the manifest records, by table: a source or remix by its name, anything else in full
    but for when it was made, which differs from one playing to the next."""
    ours = tomllib.loads(manifest.decode("utf-8")).get("compostskills", {})
    return {
        t: {
            r["name"] if t in ("remix", "source") else json.dumps(r | {"at": ""}, sort_keys=True)
            for r in ours.get(t, [])
        }
        for t in RECORDS
    }


def _card(card: dict[str, Any]) -> tuple[str, str, str]:
    return card["remix"], card["section"], card["kind"]


def _keyed(tree: Tree, rel: str) -> list[tuple[str, bytes]]:
    if rel not in tree:
        return []
    data = tree[rel][0]
    if rel != SKILL:
        return [(f"file:{rel}", data)]
    text = data.decode("utf-8", "surrogateescape")
    return [(s.key, s.text.encode("utf-8", "surrogateescape")) for s in sections.split_text(text)]


def _chunks(tree: Tree, rel: str) -> Counter[bytes]:
    return Counter(c for _, c in _keyed(tree, rel))


def _said(chunk: bytes) -> bytes:
    """A chunk without its line endings and the blank lines at its end, which nobody wrote."""
    return chunk.replace(b"\r\n", b"\n").replace(b"\r", b"\n").rstrip(b" \t\n")


def _plain(tree: Tree) -> dict[str, Any]:
    """`tree` as adopting every card can make it: whether SKILL.md can run is a note, not a card,
    and blank lines at a section's end stay as the remix has them."""

    def lines(data: bytes) -> list[bytes]:
        return [said for said in map(bytes.rstrip, _said(data).split(b"\n")) if said]

    return {r: lines(d) if r == SKILL else (d, runs) for r, (d, runs) in tree.items()}


def _upstreams_words(tree: Tree) -> set[str]:
    return {w for data, _ in tree.values() for w in re.findall(r"up\d+x", data.decode("latin-1"))}


def _named(words: set[bytes]) -> list[str]:
    return sorted(w.decode() for w in words)


def _differences(want: Tree, now: Tree) -> str:
    return "\n".join(
        f"{rel}: upstream {want.get(rel)!r}\n{' ' * len(rel)}  remix    {now.get(rel)!r}"
        for rel in sorted(want.keys() | now.keys())
        if want.get(rel) != now.get(rel)
    )


def _changes(was: Tree, after: Photo, name: str) -> str:
    return _differences(was, after.remixes.get(name, {}))
