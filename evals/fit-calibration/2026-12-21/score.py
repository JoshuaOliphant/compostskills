"""Turn the two fit reports into the metrics prereg.toml bars on.

Usage: python3 score.py <results folder>  (prints results.json there, and a short summary)
       python3 score.py --finished <report>  (exits 1 when the fit test couldn't sign in or
                                              counted no run, so it is rerun and not scored;
                                              one that reached its ceiling is a result)
"""

import json
import sys
from pathlib import Path

SUBJECT = "77636e410029491b0f52c8503ec06e4eab6482d5"  # compostskills 0.7.0
HELPFUL = "systematic-debugging"
DECOY = "brand-guidelines"


def one(report: dict) -> dict:
    verdicts = list(report["verdicts"].values())
    if len(verdicts) != 1:
        raise SystemExit(f"expected one verdict, got {report['verdicts']}")
    verdict = verdicts[0]
    runs = report["runs"]
    counted = [r for r in runs if r["result"] in ("pass", "fail")]
    costs = [r["cost_usd"] for r in counted if r["cost_usd"] is not None]
    secs = [r["seconds"] for r in counted]
    passes: dict[str, int] = {}
    for r in runs:
        passes.setdefault(r["arm"], 0)
        passes[r["arm"]] += r["result"] == "pass"
    skill_arms = [a for a in passes if a != "none"]
    opened = sum(
        1
        for r in runs
        if r["arm"] in skill_arms and any("SKILL.md" in f for f in (r.get("files_read") or []))
    )
    return {
        "verdict": verdict,
        "helps": int(verdict == "helps"),
        "hurts": int(verdict == "hurts"),
        "settled": int(verdict != "not enough runs"),
        "none_passes": passes.get("none", 0),
        "skill_passes": sum(passes[a] for a in skill_arms),
        "runs_counted": len(counted),
        "runs_errored": sum(r["result"] == "error" for r in runs),
        "skill_runs_opened_skill_md": opened,
        "spent_usd": report["spent_usd"],
        "cost_per_run_usd": round(sum(costs) / len(costs), 4) if costs else None,
        "seconds_per_run": round(sum(secs) / len(secs), 1) if secs else None,
        "stopped": report["stopped"],
        "model": report.get("model"),
    }


def finished(report: dict) -> bool:
    stopped = report["stopped"] or ""
    if "ceiling" in stopped:
        return True
    signed_out = "sign in" in stopped
    return not signed_out and any(r["result"] in ("pass", "fail") for r in report["runs"])


def main(folder: Path) -> None:
    helpful = one(json.loads((folder / f"{HELPFUL}.json").read_text()))
    decoy = one(json.loads((folder / f"{DECOY}.json").read_text()))
    metrics = {f"helpful_{k}": v for k, v in helpful.items() if k != "verdict"}
    metrics |= {f"decoy_{k}": v for k, v in decoy.items() if k != "verdict"}
    numeric = {k: v for k, v in metrics.items() if isinstance(v, (int, float))}
    out = {"ref": SUBJECT, "n": 1, "metrics": numeric}
    (folder / "results.json").write_text(json.dumps(out, indent=2) + "\n")
    print(
        f"{HELPFUL}: {helpful['verdict']} ({helpful['skill_passes']} passes with the skill, "
        f"{helpful['none_passes']} without)"
    )
    print(
        f"{DECOY}: {decoy['verdict']} ({decoy['skill_passes']} passes with the skill, "
        f"{decoy['none_passes']} without)"
    )
    for name, m in ((HELPFUL, helpful), (DECOY, decoy)):
        print(
            f"{name}: ${m['spent_usd']:.2f} spent, ${m['cost_per_run_usd']} and "
            f"{m['seconds_per_run']}s per run, stopped: {m['stopped']}, model: {m['model']}"
        )


if __name__ == "__main__":
    if sys.argv[1] == "--finished":
        sys.exit(0 if finished(json.loads(Path(sys.argv[2]).read_text())) else 1)
    main(Path(sys.argv[1]))
