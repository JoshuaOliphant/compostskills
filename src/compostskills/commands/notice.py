"""`compostskills notice`: write or check compost's NOTICE from its sources."""

import argparse

from compostskills import manifest, paths
from compostskills.context import Context
from compostskills.errors import OK, REFUSED, Refusal
from compostskills.files import replace_whole


def register(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser(
        "notice",
        help="for compost's own sources in the manifest: write the NOTICE beside it, crediting "
        "each input and frozen source",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="write nothing; exit 1 if the NOTICE is missing or out of date",
    )
    parser.set_defaults(func=run)


def run(args: argparse.Namespace, ctx: Context) -> int:
    m = manifest.open(ctx)
    found = paths.sources(m)
    if not found:
        raise Refusal(f"The manifest {m.path} has no compost sources to write a NOTICE from.")
    expected = paths.render_notice(found).encode("utf-8")
    notice = m.path.parent / paths.NOTICE
    if args.check:
        if not notice.is_file() or notice.read_bytes().replace(b"\r\n", b"\n") != expected:
            state = "is out of date" if notice.is_file() else "is missing"
            print(
                f"{notice} {state}. Write it with 'compostskills --manifest {m.path} notice'.",
                file=ctx.err,
            )
            return REFUSED
        print(f"{notice} is up to date.", file=ctx.out)
        return OK
    replace_whole(notice, expected)
    print(f"Wrote {notice}.", file=ctx.out)
    return OK
