"""Invented skills for the README's picture: a source of them, and one person's remixes."""

from pathlib import Path

from tests.conftest import RunCli
from tests.fixtures.acme import ok
from tests.fixtures.repos import MIT, make_repo


def _skill(name: str, does: str, *sections: str) -> str:
    return f"---\nname: {name}\ndescription: {does}\n---\n" + "\n".join(sections)


INTRO = """# Bug hunt

Find the cause before you touch the code. A fix for a cause you only guessed at comes back.
"""
REPRODUCE = """## Reproduce it

Get the bug to happen on demand, with one command that you can run again. Write down what you saw
and what you expected to see. If it only happens now and then, run the command in a loop until you
know how often.
"""
SHRINK = """## Make it smaller

Take things away until only what the bug needs is left. Stop when taking anything else away makes
the bug go away too.
"""
GUESS = """## Guess, then check

List three causes that would each explain what you saw. For each one, say what you would see if it
were true, then look. Change one thing at a time.
"""
LOGS = """## Add logs

Print the values on both sides of the place you suspect. Mark each line so that you can find them
all and take them out afterwards.
"""
FIX = """## Fix it

Write a test that fails because of the bug. Make it pass with the smallest change that does, then
run every other test.
"""
AFTER = """## Look back

Say in two sentences why nothing caught this sooner.
"""

SKILLS = {
    "bug-hunt": _skill(
        "bug-hunt",
        "Track a bug down to its cause before fixing it.",
        *(INTRO, REPRODUCE, SHRINK, GUESS, LOGS, FIX, AFTER),
    ),
    "release-notes": _skill(
        "release-notes",
        "Write release notes that a customer can read.",
        "# Release notes\n\nOne line for each change that a customer would notice.\n",
        "## Order\n\nNew things first, then fixes, then what will go away.\n",
        "## Words\n\nSay what a person can do now. Leave out ticket numbers and file names.\n",
    ),
    "plan-first": _skill(
        "plan-first",
        "Write a short plan and get a yes before a large change.",
        "# Plan first\n\nFor anything over an hour, write the plan down and wait for a yes.\n",
        "## The plan\n\nWhat will be different, in what order, and how you will know it worked.\n",
    ),
    "read-the-code": _skill(
        "read-the-code",
        "Learn a new codebase from the outside in.",
        "# Read the code\n\nStart where a request comes in. Follow it to its answer.\n",
        "## Take notes\n\nKeep a list of names you had to look up, with what each one means.\n",
    ),
    "test-first": _skill(
        "test-first",
        "Write the failing test before the code.",
        "# Test first\n\nOne failing test, then the least code that makes it pass, then tidy up.\n",
        "## Pick the next test\n\nThe smallest behavior that doesn't work yet.\n",
        "## When to stop\n\nWhen you can't name a case that would fail.\n",
    ),
}

MINE = {
    "bug-hunt": _skill(
        "bug-hunt",
        "Track a bug down to its cause before fixing it.",
        INTRO,
        REPRODUCE.replace(
            "with one command that you can run again.",
            "with one command that finishes in under ten seconds.",
        ).replace("If it only happens now and then, run", "If it comes and goes, run"),
        GUESS.replace("List three causes", "List three causes, likeliest first,"),
        "## Ask before you go wide\n\nStop and ask me when the cause is in a service we don't"
        " own, or when the fix\nwould change a table.\n",
        FIX,
    ),
    "release-notes": _skill(
        "release-notes",
        "Write release notes that a customer can read.",
        "# Release notes\n\nOne line for each change that a customer would notice.\n",
        "## Order\n\nNew things first, then fixes, then what will go away.\n",
        "## Words\n\nSay what a person can do now, in the present. Leave out ticket numbers.\n",
    ),
}

HANDOFF = """# Handoff

Write what the next person needs when the week changes hands.

## What is on fire

Each open alert, who has it, and what was tried.

## What to watch

Anything that was fixed this week and could come back.
"""


def make(run: RunCli, upstreams: Path, folder: Path, home: Path) -> None:
    """Brings the skills in, remixes them all and edits two, with one of the person's own."""
    files = {f"skills/{name}/SKILL.md": text for name, text in SKILLS.items()}
    files |= {
        "LICENSE": MIT,
        "skills/bug-hunt/references/tracing.md": "# Tracing\n\nFollow one request by its id.\n",
    }
    make_repo(upstreams, "northwind/skills", files)
    ok(run, "add", "northwind/skills")
    for name in SKILLS:
        ok(run, "remix", name, "--as", name)
    for name, text in MINE.items():
        (home / "remixes" / name / "SKILL.md").write_text(text)
    own = folder / "my-skills" / "on-call-handoff"
    own.mkdir(parents=True)
    (own / "SKILL.md").write_text(_skill("on-call-handoff", "Hand over the on-call week.", HANDOFF))
    ok(run, "add", "--path", str(own.parent))
    ok(run, "remix", "on-call-handoff", "--as", "on-call-handoff")
    ok(run, "view", "--mine", "on-call-handoff")
