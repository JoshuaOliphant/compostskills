"""compost's own sources in a `pile.toml`: what changed upstream of each, and moving it on.

This reads compost's `[[source]]` entries (each with a `role`, a `pin` and `feeds`). It maps each
file changed upstream of an input or reference source to the compost targets it feeds, by the same
rule as `pile.py`'s `map_changes`: a path feeds a target when it equals a `feeds` key or sits under
it as a folder. It also shows one file's change (`diff`), moves a source's version on in the file
(`advance`), and writes compost's NOTICE (`render_notice`), each as `pile.py` did.
"""

import difflib
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from compostskills.context import Context
from compostskills.errors import Refusal
from compostskills.files import replace_whole
from compostskills.manifest import Manifest
from compostskills.notice import MIT_PERMISSION
from compostskills.upstream import UpstreamUnreachable, github_adapter, is_repo

if TYPE_CHECKING:
    from compostskills.upstream.github import GitHubAdapter

# pile.py's `status` checks input sources unless asked for more; so does this. ROLES is
# pile.py's own list, which its `load` refuses anything outside.
ROLE = "input"
ROLES = ("input", "frozen", "reference")
# compost writes a pin as a full 40-character version.
_FULL_VERSION = re.compile(r"[0-9a-f]{40}")
# A version as a person gives it: as `status --paths` shows it (12 characters) up to in full.
_GIVEN = re.compile(r"[0-9a-f]{12,40}")


@dataclass(frozen=True)
class CompostSource:
    """One compost source, checked: its name, `owner/repo`, pin, `feeds`, role and credit."""

    name: str
    repo: str
    pin: str
    feeds: dict[str, list[str]]
    role: str
    license: str
    copyright: str


@dataclass(frozen=True)
class PathReport:
    source: str
    repo: str
    old: str
    new: str
    by_target: dict[str, list[str]]
    unmapped: list[str]
    role: str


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


def sources(m: Manifest, roles: tuple[str, ...] = ROLES) -> list[CompostSource]:
    """compost's sources in `m` whose role is in `roles`, in the order the manifest lists them.

    Every entry is checked first, whatever its role: by the rules `pile.py`'s `load` keeps, and
    for an `owner/repo`, a full version and a license, which compostskills needs to read upstream
    and write NOTICE. A manifest that fails is refused before any upstream is read.
    """
    found: list[CompostSource] = []
    for entry in m.compost_sources():
        name = _text(m, entry, "name")
        role = entry.get("role")
        if role not in ROLES:
            raise _refusal(m, name, f"whose 'role' is not one of {', '.join(ROLES)}")
        repo = _text(m, entry, "repo")
        if not is_repo(repo):
            raise _refusal(m, name, "whose 'repo' is not owner/repo")
        pin = _text(m, entry, "pin")
        if not _FULL_VERSION.fullmatch(pin):
            raise _refusal(m, name, "whose 'pin' is not a full version")
        feeds = _feeds(m, entry, name)
        license_ = _text(m, entry, "license")
        copyright_ = _optional(m, entry, name, "copyright")
        if role != "reference" and not copyright_:
            raise _refusal(m, name, f"with no 'copyright', which NOTICE carries for {role} sources")
        if role in roles:
            found.append(CompostSource(name, repo, pin, feeds, role, license_, copyright_))
    return found


def _optional(m: Manifest, entry: dict[str, Any], name: str, key: str) -> str:
    value = entry.get(key, "")
    if not isinstance(value, str):
        raise _refusal(m, name, f"whose '{key}' is not text")
    return value


def named(m: Manifest, name: str) -> CompostSource:
    """The compost source called `name`, of any role. Refuses when there is none."""
    for source in sources(m):
        if source.name == name:
            return source
    raise Refusal(f"The manifest {m.path} has no compost source named '{name}'.")


def report(ctx: Context, source: CompostSource) -> PathReport:
    """What changed upstream of one compost source since its pin. Raises UpstreamUnreachable."""
    adapter = github_adapter(ctx)
    new = adapter.current_version(source.repo)
    changed = adapter.changed_paths(source.repo, source.pin, new)
    by_target, unmapped = map_changes(changed, source.feeds)
    return PathReport(source.name, source.repo, source.pin, new, by_target, unmapped, source.role)


# ---- Moving a compost source on, reading one of its files, and its NOTICE.

_SHOWN = 12  # how many characters of a version a person is shown


def resolve(ctx: Context, source: CompostSource, given: str) -> str:
    """The one upstream version `given` names: in full, or its first 12 or more characters."""
    if not _GIVEN.fullmatch(given):
        raise Refusal(
            f"'{given}' is not a version. Give one as 'status --paths' shows it (12 characters) "
            "or in full."
        )
    found = github_adapter(ctx).resolve(source.repo, given)
    if not found:
        raise Refusal(f"{source.repo} has no version '{given}'.")
    if len(found) > 1:
        raise Refusal(f"More than one version of {source.repo} starts with '{given}'; give more.")
    return found[0]


def advance(ctx: Context, m: Manifest, name: str, given: str) -> tuple[str, str]:
    """Move compost source `name` on to the version `given` names, rewriting only its version
    line, as `pile.py advance` does. Returns the old and new versions."""
    source = named(m, name)
    text = m.path.read_bytes().decode("utf-8")
    line = re.compile(rf'^([ \t]*)pin = "{source.pin}"', re.MULTILINE)
    count = len(line.findall(text))
    if count == 0:
        raise Refusal(_by_hand(name, "is not written on a line of its own", m))
    if count > 1:
        raise Refusal(_by_hand(name, "is written for another source too", m))
    new = resolve(ctx, source, given)
    changed = line.sub(rf'\1pin = "{new}"', text)
    if _pin_of(changed, name) != new:  # the line found was not this source's own
        raise Refusal(_by_hand(name, "is not written on a line of its own", m))
    replace_whole(m.path, changed.encode("utf-8"))
    return source.pin, new


def _by_hand(name: str, why: str, m: Manifest) -> str:
    return f"{name}'s version {why} in {m.path}; change its 'pin' there by hand."


def _pin_of(text: str, name: str) -> object:
    entries = tomllib.loads(text).get("source", [])
    return next((e.get("pin") for e in entries if e.get("name") == name), None)


def _lines(data: bytes) -> list[str] | None:
    """A file's lines without their line endings, or None when it is not text."""
    if b"\0" in data:
        return None
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return [line.removesuffix("\r") for line in lines]


def _read(
    adapter: "GitHubAdapter", source: CompostSource, version: str, path: str
) -> bytes | Refusal | None:
    try:
        return adapter.read_file(source.repo, version, path)
    except UpstreamUnreachable:
        raise
    except Refusal as refusal:  # a folder or the like here; perhaps a file at the other end
        return refusal


def diff(ctx: Context, source: CompostSource, path: str, to: str | None) -> str:
    """One file of `source`, from its version to `to` (or the newest), as a unified diff."""
    adapter = github_adapter(ctx)
    new = resolve(ctx, source, to) if to is not None else adapter.current_version(source.repo)
    old_read = _read(adapter, source, source.pin, path)
    new_read = _read(adapter, source, new, path)
    old, upto = source.pin[:_SHOWN], new[:_SHOWN]
    old_data = None if isinstance(old_read, Refusal) else old_read
    new_data = None if isinstance(new_read, Refusal) else new_read
    if old_data is None and new_data is None:
        for read in (old_read, new_read):
            if isinstance(read, Refusal):
                raise read
        raise Refusal(f"{source.repo} has no file '{path}' at version {old} or {upto}.")
    if old_data == new_data:
        return f"{path} is the same at versions {old} and {upto}.\n"
    old_lines = [] if old_data is None else _lines(old_data)
    new_lines = [] if new_data is None else _lines(new_data)
    if old_lines is None or new_lines is None:
        return f"{path} changed between versions {old} and {upto}; it is not text.\n"
    if old_lines == new_lines:
        if old_data is None:
            return f"{path} is new at version {upto}; it is empty.\n"
        if new_data is None:
            return f"{path} is gone at version {upto}; it was empty.\n"
        return f"{path} changed only in its line endings between versions {old} and {upto}.\n"
    before = f"{path} at version {old}" if old_data is not None else f"no {path} at version {old}"
    after = f"{path} at version {upto}" if new_data is not None else f"no {path} at version {upto}"
    shown = difflib.unified_diff(old_lines, new_lines, before, after, lineterm="")
    return "\n".join(shown) + "\n"


NOTICE = "NOTICE"


def render_notice(found: list[CompostSource]) -> str:
    """compost's NOTICE, byte for byte as `pile.py`'s `render_notice` writes it: every input and
    frozen source with its license and copyright line, then the MIT text if any is MIT."""
    lines = [
        "compost is made from other people's skills, reworked. "
        "Each source below keeps its license;",
        "their copyright notices apply to the parts of compost derived from them.",
        "",
    ]
    listed = [source for source in found if source.role != "reference"]
    for source in listed:
        where = f"https://github.com/{source.repo} ({source.license})"
        lines.append(f"- {source.name}: {where}, from {source.pin[:_SHOWN]}")
        lines.append(f"  {source.copyright}")
    if any(source.license == "MIT" for source in listed):
        lines += [
            "",
            "The MIT License that those marked MIT carry, under their copyright lines above:",
            "",
            MIT_PERMISSION,
        ]
    return "\n".join(lines) + "\n"
