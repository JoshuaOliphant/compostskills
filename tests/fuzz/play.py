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
`twice` (the same command again), `cut` (a fault part way, then the same command again) and
`during` (a second command starts in the middle of the first).

A check that finds nothing to look at passes, so `did` counts what a case really did, and a
command with no fault has to answer unless `_may_refuse` says why it needn't.
"""

import contextlib
import json
import re
import shutil
import tomllib
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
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
_UPSTREAMS = re.compile(r"up\d+x")
_HALF_WRITTEN = re.compile(r"(^|/)\.[^/]+\.\w{8}$")  # as files.replace_whole names them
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
    went_back: bool = False  # upstream has been at one version twice
    moved_again: bool = False  # upstream moved between a ruling and the advance after it
    words: int = 0
    adrift: set[bytes] = field(default_factory=set)  # by-hand words only a hidden folder holds
    did: Counter[str] = field(default_factory=Counter)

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
            if what in ("grow", "lose", "say"):
                tree[rel] = (self._resectioned(data, what, *rest, who=who), runs)
            elif what == "drop":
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

    def _resectioned(
        self, data: bytes, what: str, which: int, *lines: list[str], who: str
    ) -> bytes:
        """SKILL.md with one section more, one fewer, or one saying something else, which is how
        most people change a skill. Its title and last blank lines stay."""
        parts = [c for _, c in _keyed({SKILL: (data, False)}, SKILL)]
        first = next(
            (i for i, c in enumerate(parts) if c.lstrip(b" ").startswith(b"#")), len(parts)
        )
        if what == "grow":
            at = first + which % (len(parts) - first + 1)
            parts.insert(at, self._fill(lines[0], who))
        elif first < len(parts):
            at = first + which % (len(parts) - first)
            title, _, _ = parts[at].partition(b"\n")
            parts[at] = b"" if what == "lose" else title + b"\n" + self._fill(lines[0], who)
        return b"".join(parts)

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

    def _manifest(self) -> bytes:
        path = self.world.home / "pile.toml"
        return path.read_bytes() if path.exists() else b""

    def photo(self) -> Photo:
        def each(parent: Path) -> dict[str, Tree]:
            if not parent.is_dir():
                return {}
            return {p.name: read_tree(p) for p in parent.iterdir() if p.is_dir()}

        def shown(found: dict[str, Tree]) -> dict[str, Tree]:
            return {name: tree for name, tree in found.items() if not name.startswith(".")}

        outside = {
            str(p.relative_to(self.world.root)): (b"", False)
            for parent in (self.world.root, self.world.root / "home")
            for p in parent.iterdir()
        }
        return Photo(
            remixes=shown(each(self.world.home / "remixes")),
            installed=shown(each(self._tool)),
            snapshots=shown(each(self.world.home / "snapshots")),
            manifest=self._manifest(),
            outside=outside,
        )

    # --- commands, and what every one of them promises ----------------------------------------

    def command(self, kind: str, *argv: str, writes: str | None = None, **how: Any) -> Ran:
        """Run a command and check it. `writes` names the one remix it may change."""
        before = self.photo()
        ran = self.world.run(*argv, **how)
        after = self.photo()
        fault = how.get("fault")
        said = ran.err.splitlines()[:1] or ran.out.splitlines()[:1]
        self.did[f"cut ({fault[0]})" if ran.struck and fault else kind] += 1
        self.note(
            f"$ compostskills {json.dumps(argv)[1:-1]}"
            + (f"  [{fault[0]} at file operation {fault[1]}]" if fault else "")
            + f"\n  -> {ran.trace.splitlines()[-1] if ran.trace else ran.code} {said}"
        )
        cut = f", {fault[0]}" if fault else ""
        self._holds(kind + cut, before, after, ran)
        for name, was in before.remixes.items():
            now = after.remixes.get(name, {})
            if left := [f for f in now if f not in was and _HALF_WRITTEN.search(f)]:
                raise Broken("nothing half written is left in a remix", kind + cut, str(left))
            if now != was and name != writes:
                raise Broken("only adopt changes a remix", kind + cut, _changes(was, after, name))
        if ran.code == REFUSED or (ran.trace == "stopped" and after.manifest == before.manifest):
            self._changed_nothing(kind + cut, before, after, ran)
        self._manifest_reads(kind + cut, before, after)
        new = set(after.outside) - set(before.outside) - {"home/.claude", "home/.compostskills"}
        if new:
            raise Broken("writes only in its own folders", kind + cut, f"new: {sorted(new)}")
        if ran.code not in (OK, None) and not ran.struck and not self._may_refuse(argv, before):
            raise Broken("a command that can work does", kind, ran.err)
        return ran

    def _holds(self, where: str, before: Photo, after: Photo, ran: Ran) -> None:
        """What holds however a command ended, and whatever ran beside it."""
        if ran.crash:
            raise Broken("no crash", ran.crash, ran.trace)
        if ran.code not in (OK, REFUSED, PARTIAL, None):
            raise Broken("known exit codes", where, f"exit code {ran.code}")
        self._keeps_text(where, before, after, killed=ran.code is None and ran.struck)
        self._keeps_snapshots(where, before, after)

    def _may_refuse(self, argv: tuple[str, ...], before: Photo) -> bool:
        """Whether there is a reason to refuse this command, or another check judges it."""
        kind, name = argv[0], argv[1]
        if kind == "install":
            theirs = name in before.installed and "--replace" not in argv
            own = {".compostskills.json", "NOTICE"}
            return theirs or any(p.split("/")[0] in own for p in before.remixes.get(name, {}))
        if kind == "remix":
            return SKILL not in self.held
        if kind == "add":  # a skill has to have a SKILL.md
            return "--from" in argv and not (Path(argv[2]) / SKILL).is_file()
        if kind == "rule" and "--replace" in argv:  # the way on that adopt itself names
            remix, section, ruling = argv[-3:]
            # A heading that is gone may have been renamed, and that is theirs to sort out.
            there = section in _all_keyed(before.remixes[remix])
            return ruling == "adopt" and not there
        return kind in ("rule", "advance")

    def _keeps_text(self, where: str, before: Photo, after: Photo, *, killed: bool) -> None:
        kept = words_in(*after.remixes.values(), *after.snapshots.values())
        if gone := before.mine() - kept:
            raise Broken("no text of the person's is lost", where, f"gone: {_named(gone)}")
        by_hand = words_in(*before.installed.values(), who=BY_HAND) | self.adrift
        shown = words_in(*after.installed.values(), *after.snapshots.values(), who=BY_HAND)
        lost = by_hand - shown
        if killed or self.adrift:  # what was being swapped out sits in a hidden folder beside it
            self.adrift = lost
            lost = lost - words_in(read_tree(self.world.root / "home"), who=BY_HAND)
        if lost:
            raise Broken("no installed edit is lost", where, f"gone: {_named(lost)}")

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
            _ours(after.manifest)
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
        self.went_back = True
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
        self._made(name, self.held, ran, untouched=True)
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
        self._made(name, copy, ran, untouched=False)
        return ran

    def _made(self, name: str, tree: Tree, ran: Ran, *, untouched: bool) -> None:
        if name not in _records(self._manifest())["remix"]:
            if ran.code == OK:
                raise Broken("a remix is recorded", ran.argv[0], "it isn't in the manifest")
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
        was, self.pending = self.pending, self.world.now if source["state"] == "changed" else None
        self.moved_again = self.moved_again or (bool(self.ruled) and was != self.pending)
        self.cards = [c for c in source["cards"] if c["ruling"] is None]
        for c in source["cards"]:
            if c["ruling"] is not None and _card(c) not in self.ruled:
                where = "status, upstream went back" if self.went_back else "status"
                raise Broken("every change gets a ruling of its own", where, f"ruled: {c}")
        self.in_order = self.in_order or len(self.cards) == len(source["cards"])
        if source["state"] == "changed":
            self._shows_every_change(source)
        elif self.world.versions[self.world.now][0] != self.world.versions[self.at][0]:
            raise Broken("no upstream change is dropped", "status", f"state {source['state']}")
        self.command("status", "status")  # as a person reads it
        return ran

    def _recall_pending(self) -> None:
        found = _ours(self._manifest())
        versions = [v for v, _ in self.world.versions]
        saved = [p["version"] for p in found.get("pending", [])]
        self.pending = versions.index(saved[0]) if saved else None
        self.cards = []

    def _lineage(self, name: str) -> list[Any]:
        ours = _ours(self._manifest())
        return next(r.get("lineage", []) for r in ours["remix"] if r["name"] == name)

    def _shows_every_change(self, source: dict[str, Any]) -> None:
        """Every line that came or went upstream is in a card of each remix, or a note says so."""
        old, new = self.held, self.world.skills[NAME]
        if SKILL not in new:  # the skill itself is gone, which a card or a note says
            had = SKILL in self.world.versions[self.at][1][NAME]
            if had and not (source["cards"] or source["notes"]):
                fed = any(self._lineage(name) for name in self.names)
                where = "the skill is gone" if fed else "a remix with no lineage"
                raise Broken("no upstream change is dropped", where, _differences(new, old))
            return
        was, now = _keyed(old, SKILL), _keyed(new, SKILL)
        if was != now and sorted(was) == sorted(now) and not (source["cards"] or source["notes"]):
            raise Broken("no upstream change is dropped", "a section moved", _differences(new, old))
        parts = {(k.removeprefix("file:"), k) for t in (old, new) for k in _all_keyed(t)}

        def words(keys: set[str]) -> set[str]:
            """Upstream's words in the parts of the skill known as `keys`."""
            texts = [t.get(k, b"") for t in (_all_keyed(old), _all_keyed(new)) for k in keys]
            return {w for text in texts for w in _UPSTREAMS.findall(text.decode("latin-1"))}

        noted = words({k for n, k in parts if any(f": {n} " in x for x in source["notes"])})
        changed = (_upstreams_words(old) ^ _upstreams_words(new)) - noted
        shown: dict[str, set[str]] = {}
        for name in self.names:
            cards = [c for c in source["cards"] if c["remix"] == name]
            shown[name] = {w for w in changed if any(w in c["diff"] for c in cards)}
            shown[name] |= words({c["section"] for c in cards if "They are not text" in c["diff"]})
        anywhere: set[str] = set().union(*shown.values())
        for name in self.names:
            took = {o["source_key"] for o in self._lineage(name)}
            # A part this remix never took is shown once, wherever it was taken.
            left = {k for k in _all_keyed(old) if took and k not in took}
            if missing := changed - shown[name] - (words(left) & anywhere):
                raise Broken(
                    "no upstream change is dropped",
                    "status" if took else "a remix with no lineage",
                    f"not shown for {name}: {missing}",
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
            self.did[f"ruled {ruling}"] += 1
            self.untouched[name] = self.untouched[name] and adopt
        elif ran.code == OK:
            raise Broken("a ruling is logged", where, "it isn't in the manifest")
        if ran.code == REFUSED and self.untouched[name] and "fault" not in how:
            raise Broken(
                "no stop when nothing of theirs would go", self._order(self.in_order), ran.err
            )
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
        if rel == SKILL:
            self._changed_one_section(card, where, was, now, new)
        elif card["kind"] == "removed" and rel in now:
            raise Broken("adopt does what it says", where, f"{rel} is still there")

        elif card["kind"] != "removed":
            want, old = new[rel][0], self.held.get(rel, (None,))[0]
            if want != old and _said(want) != text:
                raise Broken("adopt does what it says", where, f"{want!r} isn't in the remix")

    def _changed_one_section(
        self, card: dict[str, Any], where: str, was: Tree, now: Tree, new: Tree
    ) -> None:
        """SKILL.md is as it was but for the card's section, which is as upstream has it, where
        upstream has it."""
        section, shape = card["section"], _shape([was, self.held, new])

        def listed(tree: Tree) -> list[tuple[str, bytes]]:
            return [(k, said) for k, c in _keyed(tree, SKILL) if (said := _said(c))]

        before, after = listed(was), [said for _, said in listed(now)]
        old, want = dict(listed(self.held)).get(section), dict(listed(new)).get(section)
        rest = [said for _, said in before]
        # In a skill whose headings are all different, its place is known; otherwise any will do.
        at = [i for i, (k, said) in enumerate(before) if shape or k == section or said == old]
        put = [want] if want else []
        fits = [rest[:i] + put + rest[i + 1 :] for i in at]
        if want and (card["kind"] == "added" or old not in rest):
            fits += [rest[:i] + put + rest[i:] for i in range(len(rest) + 1)]
        elif not want and old not in rest:
            fits.append(rest)
        if after not in fits:
            raise Broken(
                "adopt changes the card's section and nothing else",
                shape or where,
                f"{section}: {rest} became {after}",
            )
        if shape or not want or section in dict(before):
            return  # one they already had stays where they put it
        order = [k for k, _ in listed(new)]
        if (place := order.index(section)) and order[place - 1] not in dict(before):
            return  # with nothing to go after, it goes at the end

        def in_order(tree: Tree) -> bool:
            places = [order.index(k) for k, _ in listed(tree) if k in order]
            return places == sorted(places)

        if in_order(was) and not in_order(now):
            raise Broken("adopt puts a section where upstream has it", where, f"{after}")

    def _order(self, in_order: bool) -> str:
        versions = [skills[NAME] for _, skills in self.world.versions]
        return _shape(versions) or f"cards ruled {'in' if in_order else 'out of'} order"

    def do_advance(self, **how: Any) -> Ran:
        before, waiting = self.pending, list(self.cards)
        ran = self.command("advance", "advance", REPO, **how)
        if ran.code == OK and waiting:
            raise Broken("advance waits for every ruling", "advance", f"unruled: {waiting[0]}")
        recorded = _ours(self._manifest())["source"][0]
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
                moved = _parts(now) == _parts(want)
                raise Broken(
                    "adopting every card gives upstream's version",
                    "a remix with no lineage"
                    if not self._lineage(name)
                    else "a section moved"
                    if moved
                    else "upstream moved again after a ruling"
                    if self.moved_again
                    else self._order(in_order),
                    _differences(want, now),
                )
        self.moved_again = False

    def do_settle(self, ruling: str) -> None:
        """Rule on every card that is left, adapting where `ruling` is refused, and move on."""
        if self.pending is None:
            return
        while self.cards:
            # On a remix they never touched, nobody should need --replace.
            ran = self.do_rule(0, ruling, not self.untouched[self.cards[0]["remix"]])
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
        ran = self.step(step, fault=(fault, at))
        if ran is not None and ran.struck and ran.code != OK:
            self.step(step)

    def do_during(self, at: int, first: list[Any], second: list[Any]) -> None:
        """`second` starts and ends in the middle of `first`: both say it worked, so both count."""
        found: dict[str, Any] = {}

        argv, beside = self._argv(first), self._argv(second)
        if argv is None or beside is None:
            return
        other: list[str] = beside

        def between() -> None:
            before = _records(self._manifest())
            ran = self.world.run(*other)
            now = _records(self._manifest())
            found.update(ran=ran, new={t: now[t] - before[t] for t in RECORDS})

        photo = self.photo()
        ran = self.world.run(*argv, during=(at, between))
        self.note(f"two at once: {argv} with {other} in the middle")
        if not found:  # the first had ended by then, and nobody looked at what it did
            raise Done
        self.did["two at once"] += 1
        after, where = self.photo(), f"{first[0]} with {second[0]} in the middle"
        self._holds(where, photo, after, found["ran"])
        self._holds(where, photo, after, ran)
        now = _records(after.manifest)
        lost = {t: new - now[t] for t, new in found["new"].items() if new - now[t]}
        if ran.code == OK and found["ran"].code == OK and lost:
            raise Broken("two commands at once both count", first[0], f"lost: {lost}")
        for look in (["status"], *(["lineage", name] for name in self.names)):
            if (last := self.command(look[0], *look)).code != OK:
                raise Broken("a command that can work does", look[0], last.err)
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
        self.did["to the end"] += 1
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


def play(
    case: Case,
    root: Path,
    *,
    git: bool = False,
    note: Callable[[str], None] = lambda _: None,
    did: Counter[str] | None = None,
) -> None:
    """Play `case` in the empty folder `root`; raises Broken at the first promise not kept."""
    player = Player(World(root, git=git), note, did=Counter() if did is None else did)
    with contextlib.suppress(Done):
        player.play(case)


# --- reading files and records --------------------------------------------------------------


@lru_cache(maxsize=64)  # each is looked at several times
def _ours(manifest: bytes) -> dict[str, Any]:
    """compostskills' own part of pile.toml."""
    return tomllib.loads(manifest.decode("utf-8")).get("compostskills", {})


def _records(manifest: bytes) -> dict[str, set[str]]:
    """What the manifest records, by table: a source or remix by its name, anything else in full
    but for when it was made, which differs from one playing to the next."""
    ours = _ours(manifest)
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


def _all_keyed(tree: Tree) -> dict[str, bytes]:
    return {k: c for rel in tree for k, c in _keyed(tree, rel)}


def _shape(trees: list[Tree]) -> str:
    """What makes sections hard to tell apart in these versions of a skill, or nothing.

    Failures known in the hard shapes must not hide one in a skill written as most are: headings
    that are all different, none under another, and frontmatter and opening text that stay."""
    texts = [t.get(SKILL, (b"", False))[0] for t in trees]
    rest = [t.removeprefix(b"---\nname: x\n---\n") for t in texts]
    tops = {t == r for t, r in zip(texts, rest, strict=True)}
    if len(tops) > 1 or any(re.search(rb"```|~~~|---|\r", r) for r in rest):
        return "odd text"
    keys = [k for t in trees for k, _ in _keyed(t, SKILL)]
    levels = {
        sections.level(part)
        for text in texts
        for part in sections.split_text(text.decode("utf-8", "surrogateescape"))
        if sections.is_heading(part.key)
    }  # of two levels, one can come to sit under another as cards are adopted
    if len(levels) > 1 or any(re.search(r" #\d+$", k) for k in keys):
        return "headings nested or repeated"
    if len({"intro" in dict(_keyed(t, SKILL)) for t in trees}) > 1:
        return "opening text comes or goes"
    return ""


def _chunks(tree: Tree, rel: str) -> Counter[bytes]:
    return Counter(c for _, c in _keyed(tree, rel))


def _parts(tree: Tree) -> list[bytes]:
    """What SKILL.md's sections say, whatever their order."""
    return sorted(_said(c) for _, c in _keyed(tree, SKILL))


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
    return {w for data, _ in tree.values() for w in _UPSTREAMS.findall(data.decode("latin-1"))}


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
