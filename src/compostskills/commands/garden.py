"""`compostskills garden`: grow every remix as a vegetable in one garden, or draw one plant."""

import argparse
import errno
from dataclasses import replace
from pathlib import Path

from compostskills import garden, manifest, remixes, sources, whose
from compostskills.context import Context
from compostskills.errors import OK, PARTIAL, Refusal, describe, stopped_by_the_computer
from compostskills.files import replace_whole
from compostskills.garden import Bed, Planted
from compostskills.garden.words import listed
from compostskills.manifest import Manifest
from compostskills.remixes import Remix
from compostskills.store import Store

FOLDER = "garden"
PAGE = "garden.html"


def register(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser(
        "garden", help="grow your remixes as vegetables on one page, or draw one of them"
    )
    which = parser.add_mutually_exclusive_group()
    which.add_argument("name", nargs="?", help="the remix to draw (default: all, in one garden)")
    which.add_argument(
        "--mine",
        nargs="+",
        metavar="REMIX",
        help="mark skills you wrote yourself: every part of their plants is a fruit",
    )
    which.add_argument("--not-mine", nargs="+", metavar="REMIX", help="take that mark off")
    parser.set_defaults(func=run)


def run(args: argparse.Namespace, ctx: Context) -> int:
    m = manifest.open(ctx)
    if args.mine or args.not_mine:
        return _mark(m, ctx, args.mine or args.not_mine, mine=bool(args.mine))
    if args.name is None:
        return _garden(m, ctx)
    remix = remixes.get(m, ctx.home, args.name)
    planted = _planted(m, ctx, remix)
    vegetable = garden.vegetables(r.source for r in remixes.all(m, ctx.home))[remix.source]
    picture = _place(ctx, f"{remix.name}.svg", "picture")
    drawn = garden.picture(planted, vegetable).encode("utf-8")
    try:
        replace_whole(picture, drawn)
    except OSError as error:
        if error.errno != errno.ENAMETOOLONG:
            raise
        raise Refusal(
            f"Can't save the picture: the name '{remix.name}' is too long for a file. It still "
            "grows in the garden: run 'compostskills garden' with no name."
        ) from error
    print(picture, file=ctx.out)
    print(planted.said, file=ctx.out)
    return OK


def _planted(m: Manifest, ctx: Context, remix: Remix) -> Planted:
    parts = whose.parts(m, Store(ctx.home), remix)
    said = garden.sentence(parts, remix.skill, mine=remix.mine)
    return Planted(remix.name, remix.skill, said, parts)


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


def _garden(m: Manifest, ctx: Context) -> int:
    """Every remix that can be read, on one page. One that can't doesn't stop the others."""
    everyone = remixes.all(m, ctx.home)
    grows = garden.vegetables(r.source for r in everyone)
    plants: dict[str, list[Planted]] = {source: [] for source in grows}
    missing: dict[str, str] = {}
    for remix in everyone:
        try:
            plants[remix.source].append(_planted(m, ctx, remix))
        except Refusal as refusal:
            missing[remix.name] = refusal.message
        except OSError as error:
            if not stopped_by_the_computer(error):
                raise
            missing[remix.name] = describe(error)
    recorded = {source.name: source for source in sources.all(m)}
    beds = [
        Bed(*garden.sign(source, recorded.get(source)), grows[source], planted)
        for source, planted in plants.items()
        if planted
    ]
    if not beds:
        if missing:
            raise Refusal("\n".join(["None of your remixes can be drawn.", *missing.values()]))
        raise Refusal(
            "You have no remixes yet, so there is nothing to grow. Make one with "
            "'compostskills remix <skill> --as <name>', then try again."
        )
    page = _place(ctx, PAGE, "garden")
    replace_whole(page, garden.page(beds, list(missing)).encode("utf-8"))
    print(page, file=ctx.out)
    print(_count([p for bed in beds for p in bed.plants]), file=ctx.out)
    for name, why in missing.items():
        print(f"'{name}' isn't in the garden. {why}", file=ctx.err)
    return PARTIAL if missing else OK


def _count(planted: list[Planted]) -> str:
    theirs = sum(any(q.whose in ("changed", "yours") for q in p.parts) for p in planted)
    told = "1 plant." if len(planted) == 1 else f"{len(planted)} plants."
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
    verb = "is" if len(marked) == 1 else "are"
    told = (
        f"{listed([r.name for r in marked])} {verb} {'' if mine else 'no longer '}marked as yours."
    )
    print(told, file=ctx.out)
    return OK
