"""`compostskills status`: what changed upstream of each source, as update cards."""

import argparse

from compostskills import drift, manifest, paths, pending, rulings, sources
from compostskills.context import Context
from compostskills.errors import OK, PARTIAL
from compostskills.store import Store
from compostskills.upstream import UpstreamUnreachable


def register(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser("status", help="show what changed upstream of your remixes")
    parser.add_argument(
        "--paths",
        action="store_true",
        help="for compost's own sources in the manifest: the files changed upstream since each "
        "version, by what they feed in compost",
    )
    parser.add_argument(
        "--references",
        action="store_true",
        help="with --paths: list compost's reference sources too, whose changes all feed nothing",
    )
    parser.set_defaults(func=run)


def _count(n: int) -> str:
    return "no update cards" if n == 0 else f"{n} update card{'' if n == 1 else 's'}"


def _show(report: drift.SourceReport, ruled: list[rulings.RulingRecord], ctx: Context) -> None:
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
        print(f"  {drift.describe(card)}", file=out)
        done = rulings.ruling_for(ruled, card)
        if done is not None:
            print(f"    Ruled: {done.ruling}.", file=out)
        if card.kind != "added":
            edited = "You have edited" if card.user_edited else "You have not edited"
            print(f"    {edited} this section in your remix.", file=out)
        elif card.user_edited:
            print(
                "    Your remix already has a section with this name. Adopt replaces it.", file=out
            )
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


def _show_paths(found: paths.PathReport, ctx: Context) -> None:
    out = ctx.out
    label = f"{found.source} ({found.repo}{', reference' if found.role == 'reference' else ''})"
    if not found.by_target and not found.unmapped:
        print(f"{label}: up to date at version {found.old[:12]}", file=out)
        return
    print(f"{label}: version {found.old[:12]} to {found.new[:12]}", file=out)
    for target in sorted(found.by_target):
        print(f"  Feeds {target}:", file=out)
        for path in found.by_target[target]:
            print(f"    {path}", file=out)
    if found.unmapped:
        print("  Feeds nothing in compost:", file=out)
        for path in found.unmapped:
            print(f"    {path}", file=out)


def run_paths(m: manifest.Manifest, ctx: Context, *, references: bool = False) -> int:
    roles = (paths.ROLE, "reference") if references else (paths.ROLE,)
    sources = paths.sources(m, roles)
    if not sources:
        which = "input or reference" if references else "input"
        print(f"No compost {which} sources in {m.path}.", file=ctx.out)
        return OK
    unreachable = False
    for source in sources:
        try:
            found = paths.report(ctx, source)
        except UpstreamUnreachable as error:
            print(f"{source.name}: {error.message}", file=ctx.err)
            unreachable = True
            continue
        _show_paths(found, ctx)
    return PARTIAL if unreachable else OK


def run(args: argparse.Namespace, ctx: Context) -> int:
    m = manifest.open(ctx)
    if args.paths or args.references:  # --references alone means the compost view too
        return run_paths(m, ctx, references=args.references)
    found = sources.all(m)
    if not found:
        print("No sources yet. Bring skills in with 'compostskills add'.", file=ctx.out)
        return OK
    store = Store(ctx.home)
    before = m.items(pending.TABLE)
    reports = [drift.check_source(ctx, m, store, s) for s in found]
    if m.items(pending.TABLE) != before:
        m.save()  # a new pending version recorded, or one cleared
    ruled = rulings.all(m)
    for report in reports:
        _show(report, ruled, ctx)
    return PARTIAL if any(r.state == "unreachable" for r in reports) else OK
