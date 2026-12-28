"""Upstreams: where a source's skills come from, and how to read them at an exact version."""

import re
from collections.abc import Iterable
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from compostskills.context import Context
from compostskills.errors import Refusal
from compostskills.sources import Source

if TYPE_CHECKING:
    from compostskills.upstream.github import GitHubAdapter

DEFAULT_GITHUB_BASE = "https://github.com"
OLDEST_GIT = "2.41"  # the first git with --attr-source, which writes files out exactly
_REPO = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?/[A-Za-z0-9._-]+$")


class UpstreamUnreachable(Refusal):
    """An upstream that could not be read. The message is one line a person can act on."""

    def __init__(self, repo: str, reason: str) -> None:
        super().__init__(f"Could not read {repo}: {reason}.")
        self.repo = repo
        self.reason = reason


class GitTooOld(Refusal):
    """This computer's git can't write a new version out, whichever source it is from, so it stops
    the whole command, unlike an upstream that can't be reached."""

    def __init__(self, found: str) -> None:
        super().__init__(
            f"This computer's git is version {found}, and reading skills from GitHub needs git "
            f"{OLDEST_GIT} or newer. Update git, then try again. Nothing was changed."
        )


class UpstreamAdapter(Protocol):
    def current_version(self, repo: str) -> str:
        """The repo's newest version: 40 lowercase hex characters."""
        ...

    def fetch(self, repo: str, version: str) -> Path:
        """A tree of the repo's files at `version`. Callers read it and never change it."""
        ...

    def check_whole(self, repo: str, version: str, paths: Iterable[str] | None = None) -> None:
        """Refuse if this disk changed a skill at `paths`, or any when None, in keeping a version
        that was fetched."""
        ...


def is_repo(text: str) -> bool:
    """Whether `text` is exactly `owner/repo`, with no `.` or `..` as the repo's name."""
    return bool(_REPO.match(text)) and text.partition("/")[2] not in (".", "..")


def parse_repo(text: str) -> str:
    """`owner/repo` from what a person typed: `owner/repo`, or a GitHub address."""
    from compostskills.tools.claude_plugins import github_repo

    repo = github_repo(text) or text.strip()
    repo = repo.removesuffix(".git")
    if not is_repo(repo):
        raise Refusal(f"'{text}' is not a GitHub repo. Give it as owner/repo, or use --path.")
    return repo


def github_adapter(ctx: Context) -> "GitHubAdapter":
    """The GitHub adapter, reading from `COMPOSTSKILLS_GITHUB_BASE` (default github.com)."""
    from compostskills.upstream.github import GitHubAdapter

    base = ctx.env.get("COMPOSTSKILLS_GITHUB_BASE") or DEFAULT_GITHUB_BASE
    return GitHubAdapter(ctx.home / "cache" / "upstream", base, env=ctx.env)


def adapter_for(source: Source, ctx: Context) -> UpstreamAdapter | None:
    """The adapter that reads `source`'s upstream; None for a local folder, which has none."""
    return None if source.kind == "local" else github_adapter(ctx)
