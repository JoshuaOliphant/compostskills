"""AC-33: no git words in anything a person reads.

Every `run_cli` call in the suite checks its stdout and stderr against `GIT_WORDS` (see
`tests/conftest.py`), so every command and outcome the other acceptance criteria drive is
checked here too, with no second copy of their setups. `scan --json` and the manifest are not
read by a person and are left out.
"""

import re

import pytest

from tests.conftest import RunCli

GIT_WORDS: tuple[str, ...] = ("commit", "branch", "merge", "rebase", "sha", "head", "clone", "pin")

# Each word and the forms git uses it in, matched whole and case-insensitive, so "committed"
# and "HEAD" are caught and "headline" or "heading" (a section's title) are not.
_FORMS = {
    "commit": "commit|commits|committed|committing",
    "branch": "branch|branches|branched",
    "merge": "merge|merges|merged|merging",
    "rebase": "rebase|rebases|rebased|rebasing",
    "sha": "sha|shas",
    "head": "head|heads",
    "clone": "clone|clones|cloned|cloning",
    "pin": "pin|pins|pinned|pinning",
}
_WORDS = "|".join(_FORMS[w] for w in GIT_WORDS)
_PATTERN = re.compile(rf"\b(?:{_WORDS})\b", re.IGNORECASE)

# Field names a person has to find in a file, quoted as that file spells them. compost's own
# pile.toml calls a source's version `pin`, and `status --paths` names that field when it is
# wrong, so the person can find it.
QUOTED_FIELDS: tuple[str, ...] = ("'pin'",)


# A file's path (anything with a "/") is upstream's or the person's own name for the file,
# such as `.changeset/remove-setup-pre-commit.md`, not compostskills' wording.
_PATH = re.compile(r"\S*/\S*")


def git_words(text: str) -> list[str]:
    """The git words in `text`, in order, leaving out file paths and the quoted field names."""
    for field in QUOTED_FIELDS:
        text = text.replace(field, "")
    return _PATTERN.findall(_PATH.sub("", text))


@pytest.mark.parametrize(
    ("text", "found"),
    [
        pytest.param("moved to the latest commit", ["commit"], id="commit"),
        pytest.param("Nothing committed yet", ["committed"], id="committed"),
        pytest.param("at HEAD now", ["HEAD"], id="upper-head"),
        pytest.param("on branch main", ["branch"], id="branch"),
        pytest.param("two branches", ["branches"], id="branches"),
        pytest.param("merged upstream", ["merged"], id="merged"),
        pytest.param("rebase first", ["rebase"], id="rebase"),
        pytest.param("its SHA is", ["SHA"], id="sha"),
        pytest.param("cloned it", ["cloned"], id="cloned"),
        pytest.param("pinned to", ["pinned"], id="pinned"),
        pytest.param("a new headline and heading", [], id="headline-heading"),
        pytest.param("snapshot sha256:ab12", [], id="snapshot-id"),
        pytest.param("version 1a2b3c4d5e6f", [], id="version"),
        pytest.param("spinning, shape, emergency", [], id="inside-other-words"),
        pytest.param("whose 'pin' is not a full version", [], id="quoted-field"),
        pytest.param("since its pin", ["pin"], id="unquoted-field"),
        pytest.param("  .changeset/remove-setup-pre-commit.md", [], id="upstream-path"),
        pytest.param("commit skills/a.md", ["commit"], id="word-beside-a-path"),
    ],
)
def test_git_words_are_matched_whole_and_in_any_case(text: str, found: list[str]) -> None:
    assert git_words(text) == found


def test_every_cli_run_is_checked_for_git_words(
    run_cli: RunCli, monkeypatch: pytest.MonkeyPatch
) -> None:
    from compostskills.commands import scan
    from compostskills.context import Context

    def says_commit(args: object, ctx: Context) -> int:
        ctx.out.write("Moved to the latest commit.\n")
        return 0

    monkeypatch.setattr(scan, "run", says_commit)
    with pytest.raises(AssertionError, match="commit"):
        run_cli("scan")


def _commands() -> list[str]:
    import pkgutil

    from compostskills import commands

    return sorted(m.name for m in pkgutil.iter_modules(commands.__path__))


@pytest.mark.parametrize("argv", [[], *([c] for c in _commands())], ids=["top", *_commands()])
def test_help_uses_plain_words(run_cli: RunCli, argv: list[str]) -> None:
    result = run_cli(*argv, "--help")
    assert result.code == 0
    assert "usage: compostskills" in result.out
