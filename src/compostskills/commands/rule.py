"""`compostskills rule`: record a ruling on one update card."""

import argparse
import shutil
import tempfile
from pathlib import Path

from compostskills import drift, manifest, remixes, rulings
from compostskills.context import Context
from compostskills.errors import OK
from compostskills.store import Store

DID = {
    "changed": "Your remix now has upstream's new version of it.",
    "added": "Your remix now has it.",
    "removed": "It is gone from your remix too.",
    "adapt": "Your remix is unchanged, for you to edit as you see fit.",
    "ignore": "Your remix is unchanged.",
}


def register(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser("rule", help="record what you decided about an update card")
    parser.add_argument("remix", help="the remix the card is for")
    parser.add_argument("section", help="the card's section, as status names it")
    parser.add_argument("ruling", choices=rulings.RULINGS, help="what to do with the change")
    parser.add_argument("--note", required=True, help="why, for whoever reads the log later")
    parser.set_defaults(func=run)


def run(args: argparse.Namespace, ctx: Context) -> int:
    m = manifest.open(ctx)
    store = Store(ctx.home)
    folder = remixes.get(m, ctx.home, args.remix).folder  # refuses a remix not recorded
    with tempfile.TemporaryDirectory() as keep:
        before = Path(keep) / "remix"
        if args.ruling == "adopt" and folder.is_dir():  # adopt writes the remix before the save
            shutil.copytree(folder, before, symlinks=True)
        record = rulings.rule(ctx, m, store, args.remix, args.section, args.ruling, args.note)
        try:
            m.save()
        except BaseException:
            if before.exists():  # a ruling the log doesn't hold leaves the remix as it was
                shutil.rmtree(folder, ignore_errors=True)
                shutil.copytree(before, folder, symlinks=True)
            raise
    card = f"{record.remix}, {drift.label(record.section)}: {drift.HEADERS[record.kind]}"
    did = DID[record.kind if record.ruling == "adopt" else record.ruling]
    print(f"Ruled {record.ruling} on {card}. {did}", file=ctx.out)
    source = remixes.get(m, ctx.home, record.remix).source
    left = len(rulings.open_cards(ctx, m, store, source))
    if left:
        print(
            f"{source} has {left} more update card{'' if left == 1 else 's'} to rule.", file=ctx.out
        )
    else:
        print(
            f"Every card for {source} is ruled. Move it on with 'compostskills advance {source}'.",
            file=ctx.out,
        )
    return OK
