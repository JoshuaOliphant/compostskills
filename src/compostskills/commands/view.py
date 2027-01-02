"""`compostskills view`: save a page of every remix that shows what the person made of each."""

import argparse
from dataclasses import replace
from pathlib import Path

from compostskills import manifest, remixes, sources, view, whose
from compostskills.context import Context
from compostskills.errors import OK, PARTIAL, Refusal, describe, stopped_by_the_computer
from compostskills.files import replace_whole
from compostskills.manifest import Manifest
from compostskills.store import Store
from compostskills.view import Skill
from compostskills.view.names import listed

PAGE = "skills.html"


def register(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser(
        "view", help="see each remix beside its original, on one page: what you edited and wrote"
    )
    _marks(parser)
    parser.set_defaults(func=run)
    # Its name before 0.9.0, for whoever still types it. With no help text, the help page leaves it
    # out.
    before = subparsers.add_parser("garden")
    before.add_argument("name", nargs="?", help=argparse.SUPPRESS)
    _marks(before)
    before.set_defaults(func=_by_its_old_name)


def _marks(parser: argparse.ArgumentParser) -> None:
    which = parser.add_mutually_exclusive_group()
    which.add_argument(
        "--mine",
        nargs="+",
        metavar="REMIX",
        help="mark skills you wrote yourself: every part of them counts as yours",
    )
    which.add_argument("--not-mine", nargs="+", metavar="REMIX", help="take that mark off")


def _by_its_old_name(args: argparse.Namespace, ctx: Context) -> int:
    told = "'compostskills garden' is now 'compostskills view'."
    if args.name is not None:
        told += " It no longer draws one skill by itself: all of them are on its page."
    print(told, file=ctx.err)
    return run(args, ctx)


def run(args: argparse.Namespace, ctx: Context) -> int:
    """Every remix that can be read, on one page. One that can't doesn't stop the others."""
    m = manifest.open(ctx)
    if args.mine or args.not_mine:
        return _mark(m, ctx, args.mine or args.not_mine, mine=bool(args.mine))
    recorded = {source.name: source for source in sources.all(m)}
    skills: list[Skill] = []
    missing: dict[str, str] = {}
    for remix in remixes.all(m, ctx.home):
        try:
            parts = whose.parts(m, Store(ctx.home), remix)
        except Refusal as refusal:
            missing[remix.name] = refusal.message
        except OSError as error:
            if not stopped_by_the_computer(error):
                raise
            missing[remix.name] = describe(error)
        else:
            credit = view.credit(remix.source, recorded.get(remix.source))
            skills.append(Skill(remix.name, remix.source, credit, parts))
    if not skills:
        if missing:
            raise Refusal("\n".join(["None of your remixes can be read.", *missing.values()]))
        raise Refusal(
            "You have no remixes yet, so there is nothing to show. Make one with "
            "'compostskills remix <skill> --as <name>', then try again."
        )
    page = _place(ctx)
    replace_whole(page, view.page(skills, list(missing)).encode("utf-8"))
    print(page, file=ctx.out)
    print(view.tally(skills), file=ctx.out)
    for name, why in missing.items():
        print(f"'{name}' isn't on the page. {why}", file=ctx.err)
    return PARTIAL if missing else OK


def _place(ctx: Context) -> Path:
    """Where the page goes, refused when a folder is there."""
    file = ctx.home.absolute() / PAGE
    if file.is_dir():
        raise Refusal(
            f"Can't save the page: {file} is a folder, and the page is a file of that name. "
            "Move the folder, then try again."
        )
    return file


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
