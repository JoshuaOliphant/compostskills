"""`compostskills status`: what changed upstream of each source, as update cards."""

import argparse
import json

from compostskills import drift, manifest, paths, pending, rulings, sources
from compostskills.context import Context
from compostskills.errors import OK, PARTIAL, Refusal
from compostskills.store import Store
from compostskills.style import paint, wanted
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
    parser.add_argument(
        "--all",
        action="store_true",
        help="also list every changed file that feeds nothing of yours, not only how many",
    )
    parser.add_argument(
        "--json", action="store_true", help="print the sources and their cards as one JSON document"
    )
    parser.set_defaults(func=run)


def _count(n: int) -> str:
    return "no update cards" if n == 0 else f"{n} update card{'' if n == 1 else 's'}"


def _files(n: int) -> str:
    return "1 changed file feeds" if n == 1 else f"{n} changed files feed"


def _diff_line(line: str, on: bool) -> str:
    if line.startswith(("+++", "---")):
        return paint(on, line, "bold")
    if line.startswith("@@"):
        return paint(on, line, "cyan")
    if line.startswith("+"):
        return paint(on, line, "green")
    if line.startswith("-"):
        return paint(on, line, "red")
    return line


def _show(
    report: drift.SourceReport, ruled: list[rulings.RulingRecord], ctx: Context, *, every: bool
) -> None:
    out, on = ctx.out, wanted(ctx)
    name = paint(on, report.source, "bold")
    if report.state == "local":
        print(f"{name}: no upstream to watch", file=out)
        return
    if report.state == "unreachable":
        print(f"{report.source}: {report.error}", file=ctx.err)
        return
    old = (report.version or "")[:12]
    if report.state == "up_to_date":
        print(f"{name}: up to date at version {old}", file=out)
        return
    new = (report.new_version or "")[:12]
    print(f"{name}: version {old} to {new}, {_count(len(report.cards))}", file=out)
    for card in report.cards:
        print(f"  {paint(on, drift.describe(card), 'bold', 'yellow')}", file=out)
        done = rulings.ruling_for(ruled, card)
        if done is not None:
            print(f"    {paint(on, f'Ruled: {done.ruling}.', 'green')}", file=out)
        if card.kind != "added":
            if card.user_edited:
                said = paint(on, "You have edited this section in your remix.", "yellow")
            else:
                said = paint(on, "You have not edited this section in your remix.", "dim")
            print(f"    {said}", file=out)
        elif card.user_edited:
            print(
                "    Your remix already has a section with this name. Adopt stops "
                "if that would replace text of your own.",
                file=out,
            )
        if card.code_files:
            code = f"Adds or changes code: {', '.join(card.code_files)}"
            print(f"    {paint(on, code, 'red')}", file=out)
        for line in card.diff.splitlines():
            print(f"    {_diff_line(line, on)}", file=out)
    for note in report.notes:
        print(f"  {note}", file=out)
    if report.feeds_nothing and every:
        print("  Changes that feed nothing of yours:", file=out)
        for path in report.feeds_nothing:
            print(f"    {path}", file=out)
    elif report.feeds_nothing:
        count = _files(len(report.feeds_nothing))
        print(
            paint(
                on,
                f"  {count} nothing of yours. 'compostskills status --all' lists them.",
                "dim",
            ),
            file=out,
        )


def _card_json(card: drift.UpdateCard, ruled: list[rulings.RulingRecord]) -> dict:
    done = rulings.ruling_for(ruled, card)
    return {
        "remix": card.remix,
        "section": card.section,  # the key, which `rule` matches before any label
        "kind": card.kind,
        "edited_in_remix": card.user_edited,
        "code_files": card.code_files,
        "diff": card.diff,
        "ruling": None if done is None else {"ruling": done.ruling, "note": done.note},
    }


def _report_json(report: drift.SourceReport, ruled: list[rulings.RulingRecord]) -> dict:
    return {
        "source": report.source,
        "state": report.state,
        "version": report.version,
        "new_version": report.new_version,
        "error": report.error,
        "cards": [_card_json(c, ruled) for c in report.cards],
        "notes": report.notes,
        "feeds_nothing": report.feeds_nothing,
    }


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
        if args.json or args.all:
            raise Refusal(
                "--json and --all work with status alone, not with --paths or --references."
            )
        return run_paths(m, ctx, references=args.references)
    found = sources.all(m)
    if not found:
        if args.json:
            print(json.dumps({"sources": []}, indent=2), file=ctx.out)
        else:
            print("No sources yet. Bring skills in with 'compostskills add'.", file=ctx.out)
        return OK
    store = Store(ctx.home)
    before = m.items(pending.TABLE)
    reports = [drift.check_source(ctx, m, store, s) for s in found]
    if m.items(pending.TABLE) != before:
        m.save()  # a new pending version recorded, or one cleared
    # Read only for cards: with none, a bad record stays the one line of the source it stopped.
    ruled = rulings.standing(ctx, m) if any(r.cards for r in reports) else []
    if args.json:
        for report in reports:
            if report.state == "unreachable":
                print(f"{report.source}: {report.error}", file=ctx.err)
        document = {"sources": [_report_json(r, ruled) for r in reports]}
        print(json.dumps(document, indent=2), file=ctx.out)
    else:
        for report in reports:
            _show(report, ruled, ctx, every=args.all)
    return PARTIAL if any(r.state == "unreachable" for r in reports) else OK
