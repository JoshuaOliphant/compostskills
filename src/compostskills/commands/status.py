"""`compostskills status`: what changed upstream of each source, as update cards."""

import argparse

from compostskills import drift, manifest, pending, sections, sources
from compostskills.context import Context
from compostskills.errors import OK, PARTIAL
from compostskills.store import Store

HEADERS: dict[drift.CardKind, str] = {
    "changed": "changed upstream",
    "added": "new in upstream",
    "removed": "removed upstream",
}


def register(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser("status", help="show what changed upstream of your remixes")
    parser.set_defaults(func=run)


def label(section: str) -> str:
    """How a section is named to a person: a file by its path, anything else by its key."""
    return section.removeprefix(sections.FILE_PREFIX)


def _count(n: int) -> str:
    return "no update cards" if n == 0 else f"{n} update card{'' if n == 1 else 's'}"


def _show(report: drift.SourceReport, ctx: Context) -> None:
    out = ctx.out
    if report.state == "local":
        print(f"{report.source}: no upstream to watch", file=out)
        return
    if report.state == "unreachable":
        print(f"{report.source}: {report.error}", file=ctx.err)
        return
    old = (report.version or "")[:12]
    if report.state == "up_to_date":
        print(f"{report.source}: up to date at version {old}", file=out)
        return
    new = (report.new_version or "")[:12]
    print(f"{report.source}: version {old} to {new}, {_count(len(report.cards))}", file=out)
    for card in report.cards:
        print(f"  {card.remix}, {label(card.section)}: {HEADERS[card.kind]}", file=out)
        edited = "You have edited" if card.user_edited else "You have not edited"
        print(f"    {edited} this section in your remix.", file=out)
        if card.code_files:
            print(f"    Adds or changes code: {', '.join(card.code_files)}", file=out)
        for line in card.diff.splitlines():
            print(f"    {line}", file=out)
    for note in report.notes:
        print(f"  {note}", file=out)
    if report.feeds_nothing:
        print("  Changes that feed nothing of yours:", file=out)
        for path in report.feeds_nothing:
            print(f"    {path}", file=out)


def run(args: argparse.Namespace, ctx: Context) -> int:
    m = manifest.open(ctx)
    found = sources.all(m)
    if not found:
        print("No sources yet. Bring skills in with 'compostskills add'.", file=ctx.out)
        return OK
    store = Store(ctx.home)
    had_pending = {s.name for s in found if pending.get(m, s.name) is not None}
    reports = [drift.check_source(ctx, m, store, s) for s in found]
    if any(
        r.state == "changed" or (r.state == "up_to_date" and r.source in had_pending)
        for r in reports
    ):
        m.save()  # a pending version recorded, or one cleared
    for report in reports:
        _show(report, ctx)
    return PARTIAL if any(r.state == "unreachable" for r in reports) else OK
