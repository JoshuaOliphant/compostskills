"""`compostskills lineage`: where each section of a remix came from, and what you changed."""

import argparse
import json

from compostskills import lineage, manifest, remixes
from compostskills.context import Context
from compostskills.errors import OK
from compostskills.fit import record
from compostskills.fit.schedule import REMIX_VS_UPSTREAM
from compostskills.store import Store
from compostskills.style import paint, wanted

_COLOR = {
    "unchanged": "dim",
    "edited": "yellow",
    "yours": "green",
    "removed": "red",
    "no_longer": "red",
}

_SHOWN = {
    "unchanged": "unchanged",
    "edited": "edited",
    "removed": "removed from your remix",
    "no_longer": "no longer in your remix",
}


def register(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser("lineage", help="show where each section of a remix came from")
    parser.add_argument("name", help="the remix")
    parser.add_argument(
        "--json", action="store_true", help="print the remix's sections as one JSON document"
    )
    parser.set_defaults(func=run)


_VERDICT_NAMES = {
    "upstream": "upstream against no skill",
    "remix": "your remix against no skill",
    REMIX_VS_UPSTREAM: "your remix against upstream",
}


def _fit_line(fit: record.FitRecord) -> str:
    tested = ", ".join(fit.snapshot_ids)
    said = "; ".join(f"{_VERDICT_NAMES.get(k, k)}: {v}" for k, v in fit.verdicts.items())
    return f"Last fit test, {fit.date}, of upstream snapshot {tested}: {said}"


def run(args: argparse.Namespace, ctx: Context) -> int:
    m = manifest.open(ctx)
    remix = remixes.get(m, ctx.home, args.name)
    entries = lineage.classify(remix, Store(ctx.home))
    fit = record.last_for(m, remix.name)
    if args.json:
        document = {
            "remix": remix.name,
            "skill": remix.skill,
            "source": remix.source,
            "sections": [
                {
                    "section": e.key,
                    "status": "yours" if e.origin is None else e.status,
                    "from": None if e.origin is None else e.origin.skill,
                    "upstream_section": None if e.origin is None else e.origin.source_key,
                    "snapshot": None if e.origin is None else e.origin.snapshot,
                }
                for e in entries
            ],
            "last_fit": None
            if fit is None
            else {"date": fit.date, "snapshots": fit.snapshot_ids, "verdicts": fit.verdicts},
        }
        print(json.dumps(document, indent=2), file=ctx.out)
        return OK
    on = wanted(ctx)
    title = paint(on, remix.name, "bold")
    print(f"{title}, a remix of {remix.skill} from {remix.source}:", file=ctx.out)
    for entry in entries:
        if entry.origin is None:
            print(f"  {entry.key}: {paint(on, 'yours', _COLOR['yours'])}", file=ctx.out)
        else:
            shown = paint(on, _SHOWN[entry.status], _COLOR[entry.status])
            print(f"  {entry.key}: from {entry.origin.skill}, {shown}", file=ctx.out)
    if fit is not None:
        print(_fit_line(fit), file=ctx.out)
    return OK
