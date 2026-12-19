"""Local git repos standing in for GitHub upstreams, so tests never touch the network.

A repo made under `root` as `owner/name` answers at `file://<root>/owner/name.git`, so tests set
`COMPOSTSKILLS_GITHUB_BASE` to `file://<root>`. Each repo allows partial downloads, so the
blobless copy the GitHub adapter keeps is exercised for real.
"""

import os
import subprocess
from collections.abc import Mapping, Set
from pathlib import Path

# A license file, as a repo would carry it.
MIT = """MIT License

Copyright (c) 2026 Skill Makers

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files.
"""

_IDENTITY = {
    "GIT_AUTHOR_NAME": "Fixture",
    "GIT_AUTHOR_EMAIL": "fixture@example.com",
    "GIT_COMMITTER_NAME": "Fixture",
    "GIT_COMMITTER_EMAIL": "fixture@example.com",
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": os.devnull,
}


def git(repo: Path, *args: str, env: Mapping[str, str] | None = None) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        check=True,
        env=os.environ | _IDENTITY | dict(env or {}),
    )
    return result.stdout.strip()


def commit(
    repo: Path,
    files: Mapping[str, str | bytes | None],
    *,
    executable: Set[str] = frozenset(),
    when: str | None = None,
) -> str:
    """Write `files` into `repo` (None deletes one) and record them; returns the new version.

    `when` dates the version, as `2026-11-20T12:00:00Z`; left out, it is dated now.
    """
    for rel, content in files.items():
        path = repo / rel
        if content is None:
            path.unlink()
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content)
        if rel in executable:
            path.chmod(0o755)
    git(repo, "add", "--all")
    dated = {} if when is None else {"GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when}
    git(repo, "commit", "--quiet", "--allow-empty", "--message", "fixture", env=dated)
    return git(repo, "rev-parse", "HEAD")


def make_repo(
    root: Path,
    name: str,
    files: Mapping[str, str | bytes],
    *,
    executable: Set[str] = frozenset(),
    when: str | None = None,
) -> Path:
    """A repo at `root/<name>.git` holding `files`, with one version recorded, dated `when`."""
    repo = root / f"{name}.git"
    repo.mkdir(parents=True)
    git(repo, "init", "--quiet", "--initial-branch", "main")
    git(repo, "config", "uploadpack.allowFilter", "true")
    git(repo, "config", "uploadpack.allowAnySHA1InWant", "true")
    commit(repo, files, executable=executable, when=when)
    return repo
