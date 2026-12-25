"""`compostskills fern`: draw a remix as a fern and save the picture."""

import argparse
from collections import Counter

from compostskills import fern, manifest, remixes, whose
from compostskills.context import Context
from compostskills.errors import OK, Refusal
from compostskills.fern import Part
from compostskills.files import replace_whole
from compostskills.store import Store

FOLDER = "ferns"


def register(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser(
        "fern", help="draw a remix as a fern, one leaflet per section, and save the picture"
    )
    parser.add_argument("name", help="the remix")
    parser.set_defaults(func=run)


def run(args: argparse.Namespace, ctx: Context) -> int:
    m = manifest.open(ctx)
    remix = remixes.get(m, ctx.home, args.name)
    parts = whose.parts(m, Store(ctx.home), remix)
    said = say(parts, remix.skill)
    folder = ctx.home.absolute() / FOLDER
    picture = folder / f"{remix.name}.svg"
    if folder.exists() and not folder.is_dir():
        raise Refusal(
            f"Can't save the fern: {folder} is a file, and the fern goes in a folder of that "
            "name. Move the file, then try again."
        )
    if picture.is_dir():
        raise Refusal(
            f"Can't save the fern: {picture} is a folder, and the fern is a file of that name. "
            "Move the folder, then try again."
        )
    replace_whole(picture, fern.draw(remix.name, remix.skill, said, parts).encode("utf-8"))
    print(picture, file=ctx.out)
    print(said, file=ctx.out)
    return OK


def say(parts: list[Part], skill: str) -> str:
    """What the fern shows, in words: how many parts, and whose words they hold."""
    main = Counter(p.whose for p in parts if not fern.is_file(p.key))
    files = Counter(p.whose for p in parts if fern.is_file(p.key))
    named = any(count for whose, count in main.items() if whose == "upstream")
    told = _tell(main, "section", skill) + _tell(files, "file", "it" if named else skill)
    return " ".join(told) or "It has no text."


def _tell(count: Counter[str], noun: str, skill: str) -> list[str]:
    came, edited, own, gone = (count[w] for w in ("upstream", "changed", "yours", "gone"))
    here = came + edited + own
    told = []
    if here:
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
