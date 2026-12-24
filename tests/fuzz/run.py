"""Play random cases for a while and report the promises that broke, each by its smallest case.

    scripts/fuzz [--minutes 10] [--workers N] [--seed N] [--out FOLDER]
    scripts/fuzz --replay CASE.json

Exits 0 when nothing new broke, 1 when something did, and 2 when the fuzzer itself didn't work.
`report.json` and `report.md` in the output folder hold what it found, ready for an issue.
The cases in `tests/fuzz/cases/` are played first. One whose issue is still open is expected to
break, and that way of breaking isn't news; one that has stopped breaking is.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import traceback
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any

from hypothesis import HealthCheck, Phase, given, seed, settings

from tests.fuzz import make
from tests.fuzz.play import Broken, Case, play

ROOT = Path(__file__).parents[2]
KEPT = Path(__file__).parent / "cases"
ROUND = 200  # cases per seed; a worker starts a new seed until its time is up


@dataclass(frozen=True)
class Kept:
    """A case from `tests/fuzz/cases/`: one that broke once, with the issue it was filed as."""

    file: str
    issue: str
    signature: str
    open: bool  # the issue isn't fixed yet, so the case still breaks
    case: Case


def kept() -> list[Kept]:
    return [
        Kept(p.name, **{k: d[k] for k in ("issue", "signature", "open", "case")})
        for p in sorted(KEPT.glob("*.json"))
        for d in [json.loads(p.read_text())]
    ]


def broken(case: Case, *, git: bool = False) -> tuple[Broken | None, list[str]]:
    """How `case` breaks, if it does, and what happened step by step."""
    told: list[str] = []
    with tempfile.TemporaryDirectory(prefix="fuzz-") as folder:
        try:
            play(case, Path(folder), git=git, note=told.append)
        except Broken as found:
            return found, [line.replace(folder, "<tmp>") for line in told]
    return None, [line.replace(folder, "<tmp>") for line in told]


# --- one worker -----------------------------------------------------------------------------


@dataclass
class Tally:
    played: int = 0
    steps: Counter[str] = field(default_factory=Counter)
    known: Counter[str] = field(default_factory=Counter)
    found: dict[str, Case] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


def one_round(
    number: int,
    tally: Tally,
    known: set[str],
    *,
    until: float,
    git: bool = False,
    cases: int = ROUND,
) -> None:
    """Play one seed's cases, stopping at the first new way to break, shrunk to its smallest."""
    target: list[str] = []
    smallest: list[Case] = []

    @seed(number)
    @settings(
        max_examples=cases,
        deadline=None,
        database=None,
        phases=[Phase.generate, Phase.shrink],
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
        report_multiple_bugs=False,
        print_blob=False,
    )
    @given(make.cases)
    def check(case: Case) -> None:
        if not target and time.monotonic() > until:
            return
        tally.played += 1
        tally.steps.update(s[0] if s[0] != "cut" else f"cut ({s[1]})" for s in case["steps"])
        found, _ = broken(case, git=git)
        if found is None:
            return
        if found.signature in known or found.signature in tally.found:
            tally.known[found.signature] += 1
            return
        if not target:
            target.append(found.signature)
        if found.signature == target[0]:  # shrinking stays on the one it started with
            smallest[:] = [case]
            raise found

    try:
        check()
    except Broken as found:
        tally.found[found.signature] = smallest[0]
    except Exception:
        tally.errors.append(traceback.format_exc())


def work(args: argparse.Namespace) -> int:
    tally = Tally()
    known = {k.signature for k in kept() if k.open}
    until = time.monotonic() + args.minutes * 60
    number = args.seed
    while time.monotonic() < until and len(tally.errors) < 3:
        one_round(number, tally, known, git=args.git, until=until)
        number += 1
    json.dump(
        {
            "played": tally.played,
            "steps": tally.steps,
            "known": tally.known,
            "found": tally.found,
            "errors": tally.errors,
        },
        sys.stdout,
    )
    return 0


# --- the whole run --------------------------------------------------------------------------


def _slug(signature: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", signature.casefold()).strip("-")[:80]


def _workers(args: argparse.Namespace) -> list[dict[str, Any]]:
    """Every worker's tally. The last one reads its upstream with git, as a real run does."""
    started = [
        subprocess.Popen(
            [sys.executable, "-m", "tests.fuzz.run", "--worker"]
            + ["--minutes", str(args.minutes), "--seed", str(args.seed + n * 1_000_000)]
            + (["--git"] if n == args.workers - 1 and n else []),
            cwd=ROOT,
            stdout=subprocess.PIPE,
            text=True,
        )
        for n in range(args.workers)
    ]
    said = [worker.communicate()[0] for worker in started]
    return [
        json.loads(s) if w.returncode == 0 else {"errors": [f"a worker ended with {w.returncode}"]}
        for w, s in zip(started, said, strict=True)
    ]


def _finding(signature: str, case: Case) -> dict[str, Any]:
    again, told = broken(case)
    if again is None:  # it may need git's own answers
        again, told = broken(case, git=True)
    return {
        "signature": signature,
        "slug": _slug(signature),
        "reproduced": again is not None and again.signature == signature,
        "detail": again.detail if again else "",
        "steps": told,
        "case": case,
    }


def report(args: argparse.Namespace) -> dict[str, Any]:
    began = time.monotonic()
    stale: list[dict[str, str]] = []
    back: list[dict[str, str]] = []
    for k in kept():
        found, _ = broken(k.case)
        if k.open and (found is None or found.signature != k.signature):
            now = found.signature if found else "nothing breaks"
            stale.append({"issue": k.issue, "file": k.file, "now": now})
        if not k.open and found is not None:
            back.append({"issue": k.issue, "file": k.file, "now": found.signature})
    tallies = _workers(args)
    smallest: dict[str, Case] = {}
    for t in tallies:
        for signature, case in t.get("found", {}).items():
            if signature not in smallest or len(json.dumps(case)) < len(
                json.dumps(smallest[signature])
            ):
                smallest[signature] = case
    issues = {k.signature: k.issue for k in kept() if k.open}
    seen: Counter[str] = Counter()
    for t in tallies:
        seen.update({s: n for s, n in t.get("known", {}).items() if s in issues})
    return {
        "version": version("compostskills"),
        "commit": subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True
        ).stdout.strip(),
        "when": datetime.now(UTC).isoformat(timespec="seconds"),
        "seed": args.seed,
        "minutes": round((time.monotonic() - began) / 60, 1),
        "played": sum(t.get("played", 0) for t in tallies),
        "steps": dict(sum((Counter(t.get("steps", {})) for t in tallies), Counter()).most_common()),
        "new": [_finding(s, c) for s, c in sorted(smallest.items())],
        "back_again": back,
        "no_longer_breaks": stale,
        "known": [{"issue": issues[s], "signature": s, "times": n} for s, n in seen.most_common()],
        "errors": [e for t in tallies for e in t.get("errors", [])],
    }


def as_text(r: dict[str, Any]) -> str:
    """The report for a person, each new finding ready to paste into an issue."""
    lines = [
        f"# Fuzz run, {r['when'][:10]}",
        "",
        f"compostskills {r['version']} ({r['commit'][:12]}), seed {r['seed']}: "
        f"{r['played']} cases in {r['minutes']} minutes, {len(r['new'])} new.",
    ]
    for f in r["new"]:
        lines += [
            "",
            f"## Fuzz: {f['signature']}",
            "",
            *([] if f["reproduced"] else ["**Did not break when played again.**", ""]),
            "```",
            *f["steps"],
            "```",
            "",
            "```",
            f["detail"].strip(),
            "```",
            "",
            "Save this as `case.json` and run `scripts/fuzz --replay case.json`:",
            "",
            "```json",
            json.dumps(f["case"]),
            "```",
        ]
    for title, key in (
        ("Fixed before, broken again", "back_again"),
        ("Now fixed", "no_longer_breaks"),
    ):
        if r[key]:
            lines += ["", f"## {title}", ""]
            lines += [f"- {k['issue']} ({k['file']}): {k['now']}" for k in r[key]]
    if r["known"]:
        lines += ["", "## Known, still open", ""]
        lines += [f"- {k['issue']}: {k['signature']} ({k['times']} times)" for k in r["known"]]
    if r["errors"]:
        lines += ["", "## The fuzzer itself failed", "", "```", *r["errors"], "```"]
    return "\n".join(lines) + "\n"


def replay(path: Path) -> int:
    case = json.loads(path.read_text())
    found, told = broken(case.get("case", case))
    print("\n".join(told))
    print(f"\n{found}" if found else "\nNothing broke.")
    return 1 if found else 0


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="scripts/fuzz", description="Play random cases for a while and report what broke."
    )
    parser.add_argument("--minutes", type=float, default=10)
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 2)
    parser.add_argument("--seed", type=int, help="default: today's date, so each day's differs")
    parser.add_argument("--out", type=Path, help="where the report goes (default: a new folder)")
    parser.add_argument("--replay", type=Path, metavar="CASE.json", help="play one saved case")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--git", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.replay:
        return replay(args.replay)
    if args.seed is None:
        args.seed = int(datetime.now(UTC).strftime("%Y%m%d"))
    if args.worker:
        return work(args)
    r = report(args)
    out = args.out or Path(tempfile.mkdtemp(prefix="fuzz-report-"))
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(r, indent=2) + "\n")
    (out / "report.md").write_text(as_text(r))
    print(as_text(r))
    print(f"The report is in {out}.")
    if r["errors"] or not r["played"]:
        return 2
    return 1 if r["new"] or r["back_again"] or r["no_longer_breaks"] else 0


if __name__ == "__main__":
    sys.exit(main())
