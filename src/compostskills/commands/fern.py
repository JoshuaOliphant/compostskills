"""`compostskills fern`: draw a remix as a fern, or grow every remix's in one gully."""

import argparse
from collections import Counter
from dataclasses import replace
from pathlib import Path

from compostskills import fern, gully, manifest, remixes, whose
from compostskills.context import Context
from compostskills.errors import OK, PARTIAL, Refusal, describe, stopped_by_the_computer
from compostskills.fern import Part
from compostskills.files import replace_whole
from compostskills.manifest import Manifest
from compostskills.sections import is_file
from compostskills.store import Store

FOLDER = "ferns"
GULLY = "gully.html"


def register(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser(
        "fern", help="draw a remix as a fern, or with no name all of them in one gully"
    )
    which = parser.add_mutually_exclusive_group()
    which.add_argument("name", nargs="?", help="the remix to draw (default: all of them, together)")
    which.add_argument(
        "--mine",
        nargs="+",
        metavar="REMIX",
        help="mark skills you wrote yourself: their ferns are violet all over",
    )
    which.add_argument("--not-mine", nargs="+", metavar="REMIX", help="take that mark off")
    parser.set_defaults(func=run)


def run(args: argparse.Namespace, ctx: Context) -> int:
    m = manifest.open(ctx)
    if args.mine or args.not_mine:
        return _mark(m, ctx, args.mine or args.not_mine, mine=bool(args.mine))
    if args.name is None:
        return _gully(m, ctx)
    remix = remixes.get(m, ctx.home, args.name)
    parts = whose.parts(m, Store(ctx.home), remix)
    said = say(parts, remix.skill, mine=remix.mine)
    picture = _place(ctx, f"{remix.name}.svg", "fern")
    replace_whole(picture, fern.draw(remix.name, remix.skill, said, parts).encode("utf-8"))
    print(picture, file=ctx.out)
    print(said, file=ctx.out)
    return OK


def _place(ctx: Context, name: str, what: str) -> Path:
    """Where the file `name` goes, refused when something else is there."""
    folder = ctx.home.absolute() / FOLDER
    file = folder / name
    if folder.exists() and not folder.is_dir():
        raise Refusal(
            f"Can't save the {what}: {folder} is a file, and the {what} goes in a folder of that "
            "name. Move the file, then try again."
        )
    if file.is_dir():
        raise Refusal(
            f"Can't save the {what}: {file} is a folder, and the {what} is a file of that name. "
            "Move the folder, then try again."
        )
    return file


def _gully(m: Manifest, ctx: Context) -> int:
    """Every remix that can be read, on one page. One that can't doesn't stop the others."""
    planted: list[gully.Planted] = []
    missing: dict[str, str] = {}
    for number, remix in enumerate(remixes.all(m, ctx.home)):
        try:
            parts = whose.parts(m, Store(ctx.home), remix)
        except Refusal as refusal:
            missing[remix.name] = refusal.message
        except OSError as error:
            if not stopped_by_the_computer(error):
                raise
            missing[remix.name] = describe(error)
        else:
            said = say(parts, remix.skill, mine=remix.mine)
            planted.append(gully.Planted(number, remix.name, remix.skill, said, parts))
    if not planted:
        if missing:
            raise Refusal("\n".join(["None of your remixes can be drawn.", *missing.values()]))
        raise Refusal(
            "You have no remixes yet, so there is nothing to grow. Make one with "
            "'compostskills remix <skill> --as <name>', then try again."
        )
    page = _place(ctx, GULLY, "gully")
    replace_whole(page, gully.page(planted, list(missing)).encode("utf-8"))
    print(page, file=ctx.out)
    print(_count(planted), file=ctx.out)
    for name, why in missing.items():
        print(f"'{name}' isn't in the gully. {why}", file=ctx.err)
    return PARTIAL if missing else OK


def _count(planted: list[gully.Planted]) -> str:
    theirs = sum(any(p.whose in ("changed", "yours") for p in f.parts) for f in planted)
    told = "1 fern." if len(planted) == 1 else f"{len(planted)} ferns."
    if not theirs:
        return told
    if len(planted) == 1:
        return f"{told} It holds words of yours."
    return f"{told} {theirs} {'holds' if theirs == 1 else 'hold'} words of yours."


def _mark(m: Manifest, ctx: Context, names: list[str], *, mine: bool) -> int:
    """Remember whether the person wrote these skills. A name that isn't there marks none."""
    marked = [remixes.get(m, ctx.home, name) for name in dict.fromkeys(names)]
    for remix in marked:
        remixes.save(m, replace(remix, mine=mine))
    m.save()
    listed = " and ".join(filter(None, [", ".join(r.name for r in marked[:-1]), marked[-1].name]))
    verb = "is" if len(marked) == 1 else "are"
    print(f"{listed} {verb} {'' if mine else 'no longer '}marked as yours.", file=ctx.out)
    return OK


def say(parts: list[Part], skill: str, *, mine: bool = False) -> str:
    """What the fern shows, in words: how many parts, and whose words they hold. `mine` is whether
    the person marked the skill as theirs."""
    main = Counter(p.whose for p in parts if not is_file(p.key))
    files = Counter(p.whose for p in parts if is_file(p.key))
    told = _tell(main, "section", skill, mine)
    told += _tell(files, "file", "it" if main["upstream"] else skill, mine)
    return " ".join(told) or "It has no text."


def _tell(count: Counter[str], noun: str, skill: str, mine: bool) -> list[str]:
    came, edited, own, gone = (count[w] for w in ("upstream", "changed", "yours", "gone"))
    here = came + edited + own
    told = []
    if here and mine:
        told.append(f"1 {noun}, yours." if here == 1 else f"{here} {noun}s, all yours.")
    elif here:
        each = [
            f"{came} came with {skill}" if came else "",
            f"{edited} you edited" if edited else "",
            f"{own} {'is' if own == 1 else 'are'} yours" if own else "",
        ]
        told.append(f"{here} {noun}{'' if here == 1 else 's'}: {', '.join(filter(None, each))}.")
    if gone:
        more = "more " if here else f"{noun}{'' if gone == 1 else 's'} "
        told.append(f"{gone} {more}{'is' if gone == 1 else 'are'} gone.")
    return told
