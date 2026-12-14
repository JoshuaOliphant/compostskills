"""compost's path-level view: which files changed upstream of a compost source, by what they feed.

This reads compost's own `[[source]]` entries in a `pile.toml` (each with a `pin` and `feeds`)
and maps each changed file to the compost targets it feeds, by the same rule as `pile.py`'s
`map_changes`: a path feeds a target when it equals a `feeds` key or sits under it as a folder.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from compostskills.context import Context
from compostskills.errors import Refusal
from compostskills.manifest import Manifest
from compostskills.upstream import github_adapter, is_repo

# pile.py's `status` checks input sources unless asked for more; so does this. ROLES is
# pile.py's own list, which its `load` refuses anything outside.
ROLE = "input"
ROLES = ("input", "frozen", "reference")
# compost writes a pin as a full 40-character version.
_FULL_VERSION = re.compile(r"[0-9a-f]{40}")


@dataclass(frozen=True)
class CompostSource:
    """One compost input source, checked: its name, `owner/repo`, pin and `feeds`."""

    name: str
    repo: str
    pin: str
    feeds: dict[str, list[str]]


@dataclass(frozen=True)
class PathReport:
    source: str
    repo: str
    old: str
    new: str
    by_target: dict[str, list[str]]
    unmapped: list[str]


def under(path: str, prefix: str) -> bool:
    """Whether `path` is `prefix` itself or sits inside it as a folder."""
    root = prefix.rstrip("/")
    return path == root or path.startswith(root + "/")


def map_changes(
    changed: list[str], feeds: Mapping[str, list[str]]
) -> tuple[dict[str, list[str]], list[str]]:
    """Each changed path under every target it feeds, and the paths that feed nothing."""
    by_target: dict[str, list[str]] = {}
    unmapped: list[str] = []
    for path in changed:
        fed = sorted(
            {t for prefix, targets in feeds.items() if under(path, prefix) for t in targets}
        )
        if not fed:
            unmapped.append(path)
        for target in fed:
            by_target.setdefault(target, []).append(path)
    return by_target, unmapped


def _text(m: Manifest, entry: dict[str, Any], key: str) -> str:
    value = entry.get(key)
    if not isinstance(value, str) or not value:
        name = entry.get("name", "unnamed")
        raise Refusal(f"The manifest {m.path} has a compost source ({name}) with no '{key}'.")
    return value


def _refusal(m: Manifest, name: str, what: str) -> Refusal:
    return Refusal(f"The manifest {m.path} has a compost source ({name}) {what}.")


def _feeds(m: Manifest, entry: dict[str, Any], name: str) -> dict[str, list[str]]:
    feeds = entry.get("feeds", {})
    if not isinstance(feeds, dict) or not all(
        isinstance(targets, list) and all(isinstance(t, str) for t in targets)
        for targets in feeds.values()
    ):
        raise _refusal(m, name, "whose 'feeds' is not a table of lists of targets")
    return feeds


def inputs(m: Manifest) -> list[CompostSource]:
    """compost's input sources in `m`, in the order the manifest lists them.

    Every entry is checked first, so a manifest it can't read is refused before any upstream is
    read and before anything is shown.
    """
    found: list[CompostSource] = []
    for entry in m.compost_sources():
        name = _text(m, entry, "name")
        role = entry.get("role")
        if role not in ROLES:
            raise _refusal(m, name, f"whose 'role' is not one of {', '.join(ROLES)}")
        if role != ROLE:
            continue
        repo = _text(m, entry, "repo")
        if not is_repo(repo):
            raise _refusal(m, name, "whose 'repo' is not owner/repo")
        pin = _text(m, entry, "pin")
        if not _FULL_VERSION.fullmatch(pin):
            raise _refusal(m, name, "whose 'pin' is not a full version")
        found.append(CompostSource(name, repo, pin, _feeds(m, entry, name)))
    return found


def report(ctx: Context, source: CompostSource) -> PathReport:
    """What changed upstream of one compost source since its pin. Raises UpstreamUnreachable."""
    adapter = github_adapter(ctx)
    new = adapter.current_version(source.repo)
    changed = adapter.changed_paths(source.repo, source.pin, new)
    by_target, unmapped = map_changes(changed, source.feeds)
    return PathReport(source.name, source.repo, source.pin, new, by_target, unmapped)
