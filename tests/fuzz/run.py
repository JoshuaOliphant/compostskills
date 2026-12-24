"""Play random cases for a while and report the promises that broke, each by its smallest case.

    scripts/fuzz [--minutes 10] [--workers N] [--seed N] [--out FOLDER] [--known FILE]
    scripts/fuzz --replay CASE.json
    scripts/fuzz --prove

Exits 0 when nothing new broke, 1 when something did, and 2 when the fuzzer itself didn't work or
did too little to say.
`report.json` and `report.md` in the output folder hold what it found, ready for an issue.
The cases in `tests/fuzz/cases/` are played first. One whose issue is still open is expected to
break, and that way of breaking isn't news; one that has stopped breaking is.
`--prove` puts known bugs in, one at a time, and exits 2 when one goes unseen.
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
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any

from hypothesis import HealthCheck, Phase, given, seed, settings

from tests.fuzz import make
from tests.fuzz.planted import PLANTED
from tests.fuzz.play import Broken, Case, play

ROOT = Path(__file__).parents[2]
KEPT = Path(__file__).parent / "cases"
# A run that never did one of these says nothing about it.
MUST_DO = (
    *(
        "to the end",
        "status",
        "lineage",
        "link",
        "install",
        "ruled adopt",
        "ruled adapt",
        "advance",
    ),
    *("cut (full)", "cut (stop)", "cut (kill)", "two at once"),
)
PROVE = 180  # seconds to see a planted bug; most take a few
SHRINK = 60  # seconds past the end that a failure may still be made smaller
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


def broken(
    case: Case, *, git: bool = False, did: Counter[str] | None = None
) -> tuple[Broken | None, list[str]]:
    """How `case` breaks, if it does, and what happened step by step."""
    told: list[str] = []
    with tempfile.TemporaryDirectory(prefix="fuzz-") as folder:
        try:
            play(case, Path(folder), git=git, note=told.append, did=did)
        except Broken as found:
            return found, [line.replace(folder, "<tmp>") for line in told]
    return None, [line.replace(folder, "<tmp>") for line in told]


# --- one worker -----------------------------------------------------------------------------


@dataclass
class Tally:
    played: int = 0
    did: Counter[str] = field(default_factory=Counter)  # what really happened in them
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
    shrink: bool = True,
) -> None:
    """Play one seed's cases, stopping at the first new way to break, shrunk to its smallest."""
    target: list[str] = []
    smallest: list[Case] = []

    @seed(number)
    @settings(
        max_examples=cases,
        deadline=None,
        database=None,
        phases=[Phase.generate, Phase.shrink] if shrink else [Phase.generate],
        suppress_health_check=[HealthCheck.too_slow, HealthCheck.data_too_large],
        report_multiple_bugs=False,
        print_blob=False,
    )
    @given(make.cases)
    def check(case: Case) -> None:
        if not target and time.monotonic() > until:
            return
        if target and time.monotonic() > until + SHRINK:
            if case == smallest[0]:
                raise Broken(target[0], "", "")
            return
        tally.played += 1
        found, _ = broken(case, git=git, did=tally.did)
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
    except Broken:
        tally.found[target[0]] = smallest[0]
    except Exception:
        tally.errors.append(traceback.format_exc())


def work(args: argparse.Namespace) -> int:
    tally = Tally()
    known = {k.signature for k in kept() if k.open} | _filed(args.known)
    until = time.monotonic() + args.minutes * 60
    number = args.seed
    while time.monotonic() < until and len(tally.errors) < 3:
        one_round(number, tally, known, git=args.git, until=until)
        number += 1
    json.dump(
        {
            "played": tally.played,
            "did": tally.did,
            "known": tally.known,
            "found": tally.found,
            "errors": tally.errors,
        },
        sys.stdout,
    )
    return 0


def seen(name: str) -> int:
    """Put one bug in and play until something new breaks, or give up."""
    PLANTED[name]()
    tally, known = Tally(), {k.signature for k in kept() if k.open}
    number, until = 0, time.monotonic() + PROVE
    while not tally.found and time.monotonic() < until and len(tally.errors) < 3:
        number += 1
        one_round(number, tally, known, until=until, shrink=False)
    print(json.dumps({"played": tally.played, "found": tally.found, "errors": tally.errors}))
    return 0


def prove(workers: int) -> int:
    """Whether every planted bug is seen. One process each, since a bug can't be taken out."""

    def one(name: str) -> dict[str, Any]:
        argv = [sys.executable, "-m", "tests.fuzz.run", "--planted", name]
        ran = subprocess.run(argv, cwd=ROOT, stdout=subprocess.PIPE, text=True)
        return json.loads(ran.stdout) if ran.returncode == 0 else {"errors": ["it ended early"]}

    missed = 0
    with ThreadPoolExecutor(workers) as pool:
        for name, said in zip(PLANTED, pool.map(one, PLANTED), strict=True):
            what = "NOT SEEN"
            for signature, case in said.get("found", {}).items():
                without = broken(case)[0]
                blame = without is None or without.signature != signature
                what = "seen" if blame else "NOT SEEN: this breaks without it, so file it first"
                what += f", after {said['played']} cases: {signature}"
            print(f"{name}: {what}", *said["errors"], sep="\n", flush=True)
            missed += not what.startswith("seen")
    print(f"{len(PLANTED) - missed} of {len(PLANTED)} planted bugs seen.")
    return 2 if missed else 0


# --- the whole run --------------------------------------------------------------------------


CHANGED = {  # what a kept case can do that it didn't before
    "back_again": "Fixed before, broken again",
    "now_fixed": "Now fixed: set `open` to false",
    "breaks_differently": "Breaks another way than its issue says",
}


def _slug(signature: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", signature.casefold()).strip("-")[:80]


def _filed(known: Path | None) -> set[str]:
    """The names in a `--known` file, with or without the "Fuzz: " their issues' titles have."""
    lines = known.read_text().splitlines() if known else []
    return {line.strip().removeprefix("Fuzz: ") for line in lines} - {""}


def _workers(args: argparse.Namespace) -> list[dict[str, Any]]:
    """Every worker's tally. The last one reads its upstream with git, as a real run does."""
    started = [
        subprocess.Popen(
            [sys.executable, "-m", "tests.fuzz.run", "--worker"]
            + ["--minutes", str(args.minutes), "--seed", str(args.seed + n * 1_000_000)]
            + (["--known", str(args.known.resolve())] if args.known else [])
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
    changed: dict[str, list[dict[str, str]]] = {title: [] for title in CHANGED}
    for k in kept():
        found, _ = broken(k.case)
        now = found.signature if found else None
        if now == (k.signature if k.open else None):
            continue
        title = "now_fixed" if now is None else "breaks_differently" if k.open else "back_again"
        changed[title].append({"issue": k.issue, "file": k.file, "now": now or "nothing breaks"})
    tallies = _workers(args)
    smallest: dict[str, Case] = {}
    for t in tallies:
        for signature, case in t.get("found", {}).items():
            if signature not in smallest or len(json.dumps(case)) < len(
                json.dumps(smallest[signature])
            ):
                smallest[signature] = case
    did = sum((Counter(t.get("did", {})) for t in tallies), Counter())
    issues = dict.fromkeys(_filed(args.known), "filed")
    issues |= {k.signature: k.issue for k in kept() if k.open}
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
        "did": dict(did.most_common()),
        "too_little": [what for what in MUST_DO if not did[what]],
        "new": [_finding(s, c) for s, c in sorted(smallest.items())],
        **changed,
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
    for key, title in CHANGED.items():
        if r[key]:
            lines += ["", f"## {title}", ""]
            lines += [f"- {k['issue']} ({k['file']}): {k['now']}" for k in r[key]]
    if r["known"]:
        lines += ["", "## Known, still open", ""]
        lines += [f"- {k['issue']}: {k['signature']} ({k['times']} times)" for k in r["known"]]
    if r["too_little"]:
        lines += ["", "## Too short a run to say", ""]
        lines += [f"It never got to: {', '.join(r['too_little'])}."]
    if r["errors"]:
        lines += ["", "## The fuzzer itself failed", "", "```", *r["errors"], "```"]
    return "\n".join(lines) + "\n"


def replay(path: Path) -> int:
    case = json.loads(path.read_text())
    found, told = broken(case.get("case", case))
    print("\n".join(told))
    print(f"\n{found}" if found else "\nNothing broke.")
    return 1 if found else 0


def main(argv: list[str] | None = None) -> int:
    """Exit 1 is a finding, so what goes wrong in the fuzzer itself has to be 2."""
    try:
        return _main(argv)
    except Exception:
        traceback.print_exc()
        return 2


def _main(argv: list[str] | None) -> int:
    parser = argparse.ArgumentParser(
        prog="scripts/fuzz", description="Play random cases for a while and report what broke."
    )
    parser.add_argument("--minutes", type=float, default=10)
    parser.add_argument("--workers", type=int, default=os.cpu_count() or 2)
    parser.add_argument("--seed", type=int, help="default: today's date, so each day's differs")
    parser.add_argument("--out", type=Path, help="where the report goes (default: a new folder)")
    parser.add_argument(
        "--known", type=Path, metavar="FILE", help="failures filed already, one name on a line"
    )
    parser.add_argument("--replay", type=Path, metavar="CASE.json", help="play one saved case")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--git", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--prove", action="store_true", help="put known bugs in and look for them")
    parser.add_argument("--planted", choices=PLANTED, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.prove:
        return prove(args.workers)
    if args.planted:
        return seen(args.planted)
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
    if r["errors"]:
        return 2
    if r["new"] or any(r[key] for key in CHANGED):
        return 1
    return 2 if r["too_little"] else 0


if __name__ == "__main__":
    sys.exit(main())
