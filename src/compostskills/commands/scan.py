"""`compostskills scan`: list the skills each tool can see, and where they came from."""

import argparse
import json
from pathlib import Path

from compostskills import tools
from compostskills.context import Context
from compostskills.errors import OK, Refusal


def register(subparsers: argparse._SubParsersAction) -> None:
    parser = subparsers.add_parser("scan", help="list installed skills and where they came from")
    parser.add_argument(
        "--project",
        action="append",
        default=[],
        type=Path,
        metavar="FOLDER",
        help="also look in this project folder (repeatable)",
    )
    parser.add_argument("--json", action="store_true", help="print the result as one JSON document")
    parser.set_defaults(func=run)


def run(args: argparse.Namespace, ctx: Context) -> int:
    projects = [p.resolve() for p in args.project]
    for project in projects:
        if not project.is_dir():
            raise Refusal(f"No project folder at {project}.")
    result = tools.ScanResult()
    for name in tools.names():
        found = tools.get(name).find(ctx.user_home, projects, ctx.env)
        result.skills += found.skills
        result.notes += found.notes
        result.places_looked += found.places_looked
    if args.json:
        document = {
            "skills": [
                {
                    "name": s.name,
                    "tool": s.tool,
                    "place": s.place,
                    "path": str(s.path),
                    "origin": s.origin,
                }
                for s in result.skills
            ],
            "notes": result.notes,
        }
        print(json.dumps(document, indent=2), file=ctx.out)
        return OK
    if not result.skills:
        print("No skills found. Looked in:", file=ctx.out)
        for place in result.places_looked:
            print(f"  {place}", file=ctx.out)
    for skill in result.skills:
        print(f"{skill.name}  [{skill.place}]  origin: {skill.origin or 'unknown'}", file=ctx.out)
    for note in result.notes:
        print(note, file=ctx.err)
    return OK
