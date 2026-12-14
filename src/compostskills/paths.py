"""compost's path-level view: which files changed upstream of a compost source, by what they feed.

This reads compost's own `[[source]]` entries in a `pile.toml` (each with a `pin` and `feeds`)
and maps each changed file to the compost targets it feeds, by the same rule as `pile.py`'s
`map_changes`: a path feeds a target when it equals a `feeds` key or sits under it as a folder.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from compostskills.context import Context
from compostskills.errors import Refusal
from compostskills.manifest import Manifest
from compostskills.upstream import github_adapter, is_repo

# pile.py's `status` checks input sources unless asked for more; so does this.
ROLE = "input"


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


def _feeds(m: Manifest, entry: dict[str, Any], name: str) -> dict[str, list[str]]:
    feeds = entry.get("feeds", {})
    if not isinstance(feeds, dict) or not all(
        isinstance(targets, list) and all(isinstance(t, str) for t in targets)
        for targets in feeds.values()
    ):
        raise Refusal(
            f"The manifest {m.path} has a compost source ({name}) whose 'feeds' is not a table "
            "of lists of targets."
        )
    return feeds


def inputs(m: Manifest) -> list[dict[str, Any]]:
    """compost's input sources in `m`, in the order the manifest lists them."""
    return [entry for entry in m.compost_sources() if entry.get("role") == ROLE]


def report(ctx: Context, m: Manifest, entry: dict[str, Any]) -> PathReport:
    """What changed upstream of one compost source since its pin. Raises UpstreamUnreachable."""
    name = _text(m, entry, "name")
    repo = _text(m, entry, "repo")
    if not is_repo(repo):
        raise Refusal(
            f"The manifest {m.path} has a compost source ({name}) whose 'repo' is not owner/repo."
        )
    pin = _text(m, entry, "pin")
    feeds = _feeds(m, entry, name)
    adapter = github_adapter(ctx)
    new = adapter.current_version(repo)
    changed = adapter.changed_paths(repo, pin, new)
    by_target, unmapped = map_changes(changed, feeds)
    return PathReport(name, repo, pin, new, by_target, unmapped)
