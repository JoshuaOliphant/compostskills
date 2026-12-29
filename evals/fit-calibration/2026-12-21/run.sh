#!/usr/bin/env bash
# The fit test's calibration run (OLI-539, AC-17), for your own Mac.
#
# Two fit tests on three bug fixes from python-humanize/humanize: obra's systematic-debugging
# skill (picked as likely to help) and Anthropic's brand-guidelines skill (a decoy about an
# unrelated subject). Each asks before it starts and stops at $5. See prereg.toml for what counts.
#
# Run it again after a stop: finished fit tests are kept and skipped.
set -euo pipefail

KIT="$(cd "$(dirname "$0")" && pwd)"
WORK="${CALIBRATION_WORK:-$HOME/compostskills-calibration}"
RESULTS="$KIT/results"
# A Mac's temp folder is reached through a link (/var leads to /private/var). compostskills 0.7.0
# allows edits under the link's name while the agent works under the real one, so its edits are
# refused. Naming the real folder here avoids that.
TMPDIR="$(cd "${TMPDIR:-/tmp}" && pwd -P)"
export TMPDIR
export COMPOSTSKILLS_HOME="$WORK/compostskills-home"
CS=(uvx --from "compostskills==0.7.0" compostskills)

HUMANIZE_REF=064703fce8ba943a3d026d69e9720f1e963b5195
SUPERPOWERS_REF=522986dabe61efd8bee711a6ffe30df679cf6195
ANTHROPIC_SKILLS_REF=c82f95bc9d46711013adb11f692bcd915f559ce0

for tool in git uv claude python3; do
  command -v "$tool" >/dev/null || { echo "This run needs $tool on your PATH." >&2; exit 1; }
done

# Every run gets a fresh Claude Code settings folder. On a Mac your sign-in is in the Keychain, filed
# under your own settings folder, so a run can't find it and needs a token instead.
if [ "$(uname)" = Darwin ] && [ ! -f "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/.credentials.json" ] &&
  [ -z "${CLAUDE_CODE_OAUTH_TOKEN:-}${ANTHROPIC_API_KEY:-}${ANTHROPIC_AUTH_TOKEN:-}" ]; then
  echo "The runs can't use your Mac's own Claude Code sign-in. README.md beside this script says" >&2
  echo "how to give them a token, under Run it. Nothing ran." >&2
  exit 1
fi

fetch() { # <owner/repo> <version> <folder>
  if [ ! -d "$3/.git" ]; then
    echo "Getting $1 ..."
    git clone -q --filter=blob:none "https://github.com/$1" "$3"
  fi
  git -C "$3" -c advice.detachedHead=false checkout -q "$2"
}

mkdir -p "$WORK" "$RESULTS"
fetch python-humanize/humanize "$HUMANIZE_REF" "$WORK/humanize"
fetch obra/superpowers "$SUPERPOWERS_REF" "$WORK/superpowers"
fetch anthropics/skills "$ANTHROPIC_SKILLS_REF" "$WORK/anthropic-skills"

# The tasks and their hidden checks go into the humanize folder, outside its saved history,
# so no copy the agent works in ever holds them.
rm -rf "$WORK/humanize/.compostskills"
cp -R "$KIT/project/.compostskills" "$WORK/humanize/"

if [ ! -f "$COMPOSTSKILLS_HOME/.skills-added" ]; then
  "${CS[@]}" add --path "$WORK/superpowers/skills/systematic-debugging"
  "${CS[@]}" add --path "$WORK/anthropic-skills/skills/brand-guidelines"
  touch "$COMPOSTSKILLS_HOME/.skills-added"
fi

for skill in systematic-debugging brand-guidelines; do
  if [ -s "$RESULTS/$skill.json" ]; then
    echo "The $skill fit test already finished; keeping $RESULTS/$skill.json."
    continue
  fi
  echo
  echo "== Fit test: $skill"
  status=0
  "${CS[@]}" fit "$skill" --project "$WORK/humanize" --ceiling 5 --json \
    > "$RESULTS/$skill.json.partial" || status=$?
  if [ -s "$RESULTS/$skill.json.partial" ]; then
    mv "$RESULTS/$skill.json.partial" "$RESULTS/$skill.json"
  else
    rm -f "$RESULTS/$skill.json.partial"
    echo "The $skill fit test wrote no report (exit $status). Nothing to score yet." >&2
    exit "$status"
  fi
  # A fit test that couldn't sign in, or counted no run, is no result: keep it aside so the next
  # start runs it again, and don't start the other one. One that reached its ceiling is a result.
  if ! python3 "$KIT/score.py" --finished "$RESULTS/$skill.json"; then
    aside="$RESULTS/$skill.stopped-$(date +%Y%m%d-%H%M%S).json"
    mv "$RESULTS/$skill.json" "$aside"
    echo "The $skill fit test stopped before it had a result. $aside says why, run by run." >&2
    echo "Fix that, then start this again. prereg.toml allows one rerun." >&2
    exit 1
  fi
done

echo
python3 "$KIT/score.py" "$RESULTS" | tee "$RESULTS/summary.txt"
echo
echo "Send everything in $RESULTS back to Claude to score it."
