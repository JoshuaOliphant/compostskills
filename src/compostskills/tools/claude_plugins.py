"""Skills inside installed Claude Code plugins, and the origin of each one.

Plugins and marketplaces are read the way compost's `claude_config.py` reads them: `claude plugin
list --json` for installed plugins, `claude plugin marketplace list --json` for each marketplace's
own repo and local copy, and that copy's `.claude-plugin/marketplace.json` for each plugin entry.
A plugin's origin comes from its own entry in the catalog: the marketplace's repo and the entry's
folder when the entry points inside the marketplace, the entry's repo when it points elsewhere.
"""

import json
import posixpath
import re
import shutil
import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from compostskills.tools import InstalledSkill, skill_folders

TOOL = "Claude Code"
TIMEOUT_SECONDS = 60
_SHORTHAND = re.compile(r"^[\w.-]+/[\w.-]+$")
_GITHUB_URL = re.compile(r"^(?:https://|git@)github\.com[/:]([^/]+/[^/]+?)(?:\.git)?/?$")


class ClaudeCliMissing(Exception):
    """The `claude` command isn't on the PATH, so plugins can't be listed."""


class ClaudeCliFailed(Exception):
    """The `claude` command ran but didn't give a usable answer."""


def _claude_json(env: Mapping[str, str], *args: str) -> list[dict[str, Any]]:
    exe = shutil.which("claude", path=env.get("PATH", ""))
    if exe is None:
        raise ClaudeCliMissing
    command = " ".join(["claude", *args])
    try:
        result = subprocess.run(
            [exe, *args, "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
            env=dict(env),
            stdin=subprocess.DEVNULL,
            timeout=TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        raise ClaudeCliFailed(f"{command} gave no answer in {TIMEOUT_SECONDS} seconds") from None
    except (OSError, UnicodeDecodeError) as error:
        raise ClaudeCliFailed(f"{command} could not be run: {error}") from error
    if result.returncode != 0:
        said = (result.stderr.strip() or result.stdout.strip()).splitlines()
        raise ClaudeCliFailed(f"{command} failed: {said[0] if said else 'no message'}")
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise ClaudeCliFailed(f"{command} printed no JSON: {error}") from error
    if not isinstance(data, list):
        raise ClaudeCliFailed(f"{command} did not print a list")
    return [item for item in data if isinstance(item, dict)]


def github_repo(url: str) -> str | None:
    """`owner/repo` from a GitHub address, or None for anything else."""
    match = _GITHUB_URL.match(url.strip())
    return match.group(1) if match else None


def _marketplace_repo(record: Mapping[str, Any]) -> str | None:
    if record.get("source") == "github" and isinstance(record.get("repo"), str):
        return record["repo"]
    url = record.get("url")
    return github_repo(url) if isinstance(url, str) else None


def _join(*parts: str) -> str:
    """Repo-relative folder from parts like `./plugins/p`; empty parts are dropped."""
    joined = posixpath.normpath(posixpath.join(*(p for p in parts if p))) if any(parts) else ""
    return "" if joined == "." else joined


def entry_origin(
    entry: Mapping[str, Any], marketplace_repo: str | None, plugin_root: str
) -> str | None:
    """`owner/repo/<plugin folder>` for one catalog entry; None when it names no GitHub repo.

    Follows Claude Code's marketplace reference: a string source is a folder inside the
    marketplace, written `./...` (or `.` for its root), or a bare name under
    `metadata.pluginRoot`; `github`, `url` and `git-subdir` sources point at another repo.
    """
    source = entry.get("source")
    if isinstance(source, str):
        if marketplace_repo is None:
            return None
        if source == "." or source.startswith("./"):
            folder = _join(source)
        elif "/" not in source:
            folder = _join(plugin_root, source)
        else:
            return None
        if folder.startswith(".."):
            return None
        return f"{marketplace_repo}/{folder}" if folder else marketplace_repo
    if not isinstance(source, dict):
        return None
    kind, url = source.get("source"), source.get("url")
    repo, folder = None, ""
    if kind == "github" and isinstance(source.get("repo"), str):
        repo = source["repo"]
    elif kind == "url" and isinstance(url, str):
        repo = github_repo(url)
    elif kind == "git-subdir" and isinstance(url, str):
        repo = url if _SHORTHAND.match(url) else github_repo(url)
        folder = _join(source["path"]) if isinstance(source.get("path"), str) else ""
    if repo is None or folder.startswith(".."):
        return None
    return f"{repo}/{folder}" if folder else repo


def _catalog_origins(record: Mapping[str, Any]) -> dict[str, str | None]:
    """Each plugin name in a marketplace's local catalog, mapped to its origin."""
    location = record.get("installLocation")
    if not isinstance(location, str):
        return {}
    try:
        catalog = json.loads(
            (Path(location) / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8")
        )
    except (OSError, ValueError):
        return {}
    if not isinstance(catalog, dict) or not isinstance(catalog.get("plugins"), list):
        return {}
    metadata = catalog.get("metadata")
    root = metadata.get("pluginRoot") if isinstance(metadata, dict) else None
    repo = _marketplace_repo(record)
    return {
        entry["name"]: entry_origin(entry, repo, root if isinstance(root, str) else "")
        for entry in catalog["plugins"]
        if isinstance(entry, dict) and isinstance(entry.get("name"), str)
    }


def _shown(plugin_id: str, scope: str) -> str:
    """How one install of a plugin is told apart: its full id, and its scope when not user."""
    return plugin_id if scope in ("", "user") else f"{plugin_id}, {scope} scope"


def plugin_skills(env: Mapping[str, str], notes: list[str]) -> list[InstalledSkill]:
    """Every skill in every installed plugin, with its origin when the catalog names one.

    A plugin whose skills folder can't be read is left out, with a line in `notes` saying so. A
    plugin installed more than once (from two marketplaces, or in two scopes) is labelled by each
    install's full id, with a line in `notes` naming them.
    """
    plugins = _claude_json(env, "plugin", "list")
    origins: dict[str, dict[str, str | None]] = {}
    for record in _claude_json(env, "plugin", "marketplace", "list"):
        if isinstance(record.get("name"), str):
            origins[record["name"]] = _catalog_origins(record)
    installs: list[tuple[str, str, str, Path]] = []  # (name, plugin id, scope, install path)
    for plugin in plugins:
        plugin_id, install = plugin.get("id"), plugin.get("installPath")
        if not (isinstance(plugin_id, str) and isinstance(install, str)):
            continue
        if plugin.get("enabled") is False:  # turned off, so Claude Code doesn't load its skills
            continue
        scope = plugin.get("scope")
        name = plugin_id.partition("@")[0]
        installs.append((name, plugin_id, scope if isinstance(scope, str) else "", Path(install)))
    ways: dict[str, list[str]] = {}
    for name, plugin_id, scope, _install in installs:
        shown = _shown(plugin_id, scope)
        if shown not in ways.setdefault(name, []):
            ways[name].append(shown)
    for name, shown in ways.items():
        if len(shown) > 1:
            notes.append(
                f"Plugin {name} is installed {len(shown)} times ({'; '.join(shown)}), "
                "and Claude Code loads the skills of each."
            )
    skills: list[InstalledSkill] = []
    seen: set[Path] = set()
    for name, plugin_id, scope, install in installs:
        marketplace = plugin_id.partition("@")[2]
        base = origins.get(marketplace, {}).get(name)
        try:
            folders = skill_folders(install / "skills")
        except OSError:
            notes.append(f"Plugin {name}'s skills could not be read ({install}/skills).")
            continue
        label = _shown(plugin_id, scope) if len(ways[name]) > 1 else name
        for folder in folders:
            if folder in seen:
                continue
            seen.add(folder)
            origin = f"{base}/skills/{folder.name}" if base else None
            skills.append(
                InstalledSkill(folder.name, TOOL, f"{TOOL}, plugin {label}", folder, origin)
            )
    return skills
