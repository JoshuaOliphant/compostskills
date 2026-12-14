# ABOUTME: Reads compost's pile.toml: the sources compost was made from, and the plugins and skills it replaces.
# ABOUTME: CLI: `status` (`--references` too)/`advance`/`notice` track upstream sources, `discover` finds untracked skill repos;
# ABOUTME: `replaced` turns off superseded skills and uninstalls plugins their marketplace no longer lists.
import argparse
import dataclasses
import json
import re
import shutil
import subprocess
import sys
import tomllib
from dataclasses import MISSING, dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import claude_config

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
PILE = PLUGIN_ROOT / "pile.toml"
CLONES = Path.home() / ".cache" / "compost" / "upstream"
UNMAPPED_SHOWN = 20

ROLES = ("input", "frozen", "reference")
FULL_SHA = re.compile(r"[0-9a-f]{40}")


@dataclass(frozen=True)
class Source:
    name: str
    repo: str
    role: str
    license: str
    pin: str
    feeds: dict[str, list[str]] = field(default_factory=dict, hash=False)
    note: str = ""
    copyright: str = ""


@dataclass
class Drift:
    source: Source
    head: str
    by_target: dict[str, list[str]]
    unmapped: list[str]


@dataclass(frozen=True)
class Replaces:
    plugins: tuple[str, ...]
    skills: tuple[str, ...]


@dataclass(frozen=True)
class Pile:
    sources: list[Source]
    replaces: Replaces


class PileError(Exception):
    pass


def load(path: Path = PILE) -> Pile:
    try:
        data = tomllib.loads(path.read_text())
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise PileError(f"cannot read {path}: {error}") from error
    fields = {f.name for f in dataclasses.fields(Source)}
    required = {f.name for f in dataclasses.fields(Source) if f.default is MISSING and f.default_factory is MISSING}
    sources = []
    for index, entry in enumerate(data.get("source", [])):
        label = f"source {index + 1} ({entry.get('name', 'unnamed')})"
        if missing := sorted(required - entry.keys()):
            raise PileError(f"{label}: missing {', '.join(missing)}")
        if unknown := sorted(entry.keys() - fields):
            raise PileError(f"{label}: unknown field {', '.join(unknown)}")
        if entry["role"] not in ROLES:
            raise PileError(f"{entry['name']}: role must be one of {', '.join(ROLES)}, not {entry['role']!r}")
        if entry["role"] != "reference" and not entry.get("copyright"):
            raise PileError(
                f"{entry['name']}: needs its copyright line, which NOTICE carries for every {entry['role']} source"
            )
        sources.append(Source(**entry))
    table = data.get("replaces", {})
    return Pile(sources, Replaces(tuple(table.get("plugins", [])), tuple(table.get("skills", []))))


def map_changes(changed: list[str], feeds: dict[str, list[str]]) -> tuple[dict[str, list[str]], list[str]]:
    by_target: dict[str, list[str]] = {}
    unmapped = []
    for path in changed:
        fed = sorted({target for prefix, targets in feeds.items() if _under(path, prefix) for target in targets})
        if not fed:
            unmapped.append(path)
        for target in fed:
            by_target.setdefault(target, []).append(path)
    return by_target, unmapped


def _under(path: str, prefix: str) -> bool:
    root = prefix.rstrip("/")
    return path == root or path.startswith(root + "/")


def git(*args: str) -> str:
    try:
        result = subprocess.run(["git", *args], capture_output=True, text=True, check=False)
    except FileNotFoundError as error:
        raise PileError("git not found on PATH") from error
    if result.returncode != 0:
        raise PileError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def clone_path(repo: str) -> Path:
    return CLONES / repo.replace("/", "_")


def sync_clone(repo: str) -> Path:
    """Keeps a blobless clone, since GitHub's compare API stops listing files at 300."""
    path = clone_path(repo)
    if not (path / ".git").exists():
        url = f"https://github.com/{repo}.git"
        git("clone", "--quiet", "--filter=blob:none", "--no-checkout", url, str(path))
    else:
        git("-C", str(path), "fetch", "--quiet", "--prune", "origin")
        git("-C", str(path), "remote", "set-head", "origin", "--auto")
    return path


def git_compare(repo: str, pin: str) -> tuple[str, list[str]]:
    path = sync_clone(repo)
    head = git("-C", str(path), "rev-parse", "origin/HEAD").strip()
    output = git("-C", str(path), "diff", "--name-only", "--no-renames", "-z", pin, head)
    return head, sorted(name for name in output.split("\0") if name)


def drift(sources: list[Source], roles: tuple[str, ...] = ("input",)) -> list[Drift]:
    """Inputs by default; `roles` adds references, whose changes all feed nothing, so their new skills can be read."""
    report = []
    for source in sources:
        if source.role not in roles:
            continue
        head, changed = git_compare(source.repo, source.pin)
        by_target, unmapped = map_changes(changed, source.feeds)
        report.append(Drift(source, head, by_target, unmapped))
    return report


def is_mechanism(target: str) -> bool:
    """A `feeds` target names a compost skill, `canon` for the essays, or a mechanism: `hooks` for compost's hooks
    as a whole, or `hooks/<mod>` for one mod in its hooks/ directory."""
    return target == "hooks" or target.startswith("hooks/")


def target_label(target: str) -> str:
    if is_mechanism(target):
        return f"mechanism {target}"
    return "canon" if target == "canon" else f"compost:{target}"


def _target_order(target: str) -> tuple[int, str]:
    return (2 if is_mechanism(target) else 1 if target == "canon" else 0, target)


def render_status(report: list[Drift]) -> str:
    lines = []
    for item in report:
        source = item.source
        label = f"{source.name} ({source.repo}{', reference' if source.role == 'reference' else ''})"
        if not item.by_target and not item.unmapped:
            lines.append(f"{label}: nothing new since {source.pin[:7]}")
            continue
        lines.append(f"{label}: {source.pin[:7]} → {item.head}")
        lines.append(f"  diffs: git -C {clone_path(source.repo)} diff {source.pin} {item.head} -- <path>")
        for target in sorted(item.by_target, key=_target_order):
            lines.append(f"  {target_label(target)}")
            lines.extend(f"    {path}" for path in item.by_target[target])
        if item.unmapped:
            lines.append("  feed nothing in compost:")
            lines.extend(f"    {path}" for path in item.unmapped[:UNMAPPED_SHOWN])
            if len(item.unmapped) > UNMAPPED_SHOWN:
                lines.append(f"    and {len(item.unmapped) - UNMAPPED_SHOWN} more")
    return "\n".join(lines)


def advance(path: Path, name: str, commit: str) -> tuple[str, str]:
    sources = {source.name: source for source in load(path).sources}
    if name not in sources:
        raise PileError(f"no source named {name!r} in {path.name}")
    source = sources[name]
    if not FULL_SHA.fullmatch(commit):
        raise PileError(
            f"pass the full commit hash `status` printed, not {commit!r}: a ref or short hash resolves after the "
            "fetch, so it can move the pin past changes nobody ruled on"
        )
    old = f'pin = "{source.pin}"'
    text = path.read_text()
    if text.count(old) == 0:
        raise PileError(f"{name}'s pin is not written as `{old}` in {path.name}; edit it by hand")
    if text.count(old) > 1:
        raise PileError(f"{name}'s pin {source.pin} is shared with another source; edit {path.name} by hand")
    clone = sync_clone(source.repo)
    try:
        resolved = git("-C", str(clone), "rev-parse", "--verify", "--quiet", f"{commit}^{{commit}}").strip()
    except PileError as error:
        raise PileError(f"{commit} is not a commit in {source.repo}") from error
    path.write_text(text.replace(old, f'pin = "{resolved}"'))
    return source.pin, resolved


MIT_PERMISSION = """\
Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE."""


def render_notice(sources: list[Source]) -> str:
    lines = [
        "compost is made from other people's skills, reworked. Each source below keeps its license;",
        "their copyright notices apply to the parts of compost derived from them.",
        "",
    ]
    listed = [source for source in sources if source.role != "reference"]
    for source in listed:
        lines.append(f"- {source.name}: https://github.com/{source.repo} ({source.license}), from {source.pin[:12]}")
        lines.append(f"  {source.copyright}")
    if any(source.license == "MIT" for source in listed):
        lines += [
            "",
            "The MIT License that those marked MIT carry, under their copyright lines above:",
            "",
            MIT_PERMISSION,
        ]
    return "\n".join(lines) + "\n"


@dataclass
class Active:
    plugins: list[str]
    synced: list[str]
    skills: list[str]
    orphaned: list[tuple[str, str]]
    duplicates: list[str] = field(default_factory=list)


def find_active(
    replaces: Replaces, config: claude_config.Config, keep_orphans: bool, root: Path = PLUGIN_ROOT
) -> Active:
    """`plugins` are the superseded plugins to disable: one that is also orphaned is left out, since it is
    uninstalled instead, unless `keep_orphans`. compost installed under another id than the one at `root`, the copy
    running now, counts as superseded; `[replaces]` can't list it, since either id may be the one running."""
    listed = [plugin_id for plugin_id in replaces.plugins if config.plugin_enabled(plugin_id)]
    duplicates = [plugin_id for plugin_id in config.other_installs(root) if plugin_id not in listed]
    listed += duplicates
    orphaned = config.orphaned
    uninstalling = set() if keep_orphans else {plugin_id for plugin_id, _ in orphaned}
    return Active(
        plugins=[
            plugin_id for plugin_id in listed if not config.is_synced(plugin_id) and plugin_id not in uninstalling
        ],
        synced=[plugin_id for plugin_id in listed if config.is_synced(plugin_id)],
        skills=[name for name in replaces.skills if config.skill_active(name)],
        orphaned=orphaned,
        duplicates=duplicates,
    )


def render_active(active: Active, keep_orphans: bool) -> str:
    def mark(plugin_id: str) -> str:
        return (
            " (compost itself, a second install, so every skill loads twice)" if plugin_id in active.duplicates else ""
        )

    def named(plugin_ids: list[str]) -> str:
        return ", ".join(f"{plugin_id}{mark(plugin_id)}" for plugin_id in plugin_ids)

    if active.plugins or active.synced or active.skills:
        lines = ["compost replaces these, and they are still active here:"]
    else:
        lines = ["Nothing compost replaces is active here."]
    if active.plugins:
        lines.append(f"  plugins to disable: {named(active.plugins)}")
    if active.skills:
        lines.append(f"  skills to set off in skillOverrides: {', '.join(active.skills)}")
    if active.synced:
        lines.append(f"  synced from claude.ai, turn off in your claude.ai settings: {named(active.synced)}")
    if active.orphaned:
        lines.append("Installs their marketplace no longer lists:")
        orphans = ", ".join(f"{plugin_id} ({scope} scope){mark(plugin_id)}" for plugin_id, scope in active.orphaned)
        lines.append(f"  {'kept, as --keep-orphans asked' if keep_orphans else 'plugins to uninstall'}: {orphans}")
    return "\n".join(lines)


def replaced(pile: Path, claude_dir: Path, apply: bool, keep_orphans: bool = False, root: Path = PLUGIN_ROOT) -> str:
    """With `apply`, disables superseded plugins, sets superseded skills off, and uninstalls orphaned installs unless
    `keep_orphans`. A superseded plugin that is also orphaned is uninstalled rather than disabled, unless kept. An
    uninstall keeps the plugin's data directory, since a delisted plugin cannot be reinstalled."""
    active = find_active(load(pile).replaces, claude_config.read(claude_dir), keep_orphans, root)
    orphans = [] if keep_orphans else active.orphaned
    report = render_active(active, keep_orphans)
    if not apply or not (active.plugins or active.skills or orphans):
        return report
    for plugin_id in active.plugins:
        claude_config.claude("plugin", "disable", plugin_id, "--json", claude_dir=claude_dir)
    if active.skills:
        claude_config.turn_off_skills(claude_dir, active.skills)
    for plugin_id, scope in orphans:
        claude_config.claude(
            "plugin", "uninstall", plugin_id, "--scope", scope, "--keep-data", "--json", claude_dir=claude_dir
        )
    done = [f"disabled {len(active.plugins)} plugins", f"set {len(active.skills)} skills off in skillOverrides"]
    if orphans:
        done.append(f"uninstalled {len(orphans)} installs their marketplace no longer lists")
    remaining = f"; still to do by hand: {', '.join(active.synced)} on claude.ai" if active.synced else ""
    return f"{report}\n{'; '.join(done)}{remaining}. Restart Claude Code to apply."


DISCOVER_CLONES = Path.home() / ".cache" / "compost" / "discover"
REPOS_PER_SEARCH = 8
CHECK_LIMIT = 40
GITHUB_URL = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+?)(?:\.git)?/?$")


@dataclass(frozen=True)
class Marketplace:
    repo: str
    categories: tuple[str, ...] = ()


@dataclass(frozen=True)
class Discover:
    queries: tuple[str, ...]
    marketplaces: tuple[Marketplace, ...]
    declined: dict[str, str]
    min_stars: int
    active_days: int


@dataclass
class Candidate:
    repo: str
    stars: int
    pushed: str
    description: str
    found_by: list[str]
    skills: int = 0
    hooks: bool = False
    agents: bool = False
    unreadable: str = ""


def load_discover(path: Path = PILE) -> Discover:
    try:
        table = tomllib.loads(path.read_text()).get("discover")
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise PileError(f"cannot read {path}: {error}") from error
    if not table:
        raise PileError(f"{path.name} has no [discover] table, so there is nothing to search for")
    marketplaces = tuple(
        Marketplace(entry["repo"], tuple(entry.get("categories", []))) for entry in table.get("marketplace", [])
    )
    return Discover(
        queries=tuple(table.get("queries", [])),
        marketplaces=marketplaces,
        declined={repo.lower(): reason for repo, reason in table.get("declined", {}).items()},
        min_stars=table.get("min_stars", 0),
        active_days=table.get("active_days", 90),
    )


def gh_search(query: str, per_page: int) -> list[dict]:
    """One GitHub repository search, most stars first, through the gh CLI so its auth and proxy settings apply."""
    command = ["gh", "api", "-X", "GET", "search/repositories", "-f", f"q={query}", "-f", "sort=stars"]
    command += ["-f", f"per_page={per_page}"]
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=False)
    except FileNotFoundError as error:
        raise PileError("gh not found on PATH; discover searches GitHub through it") from error
    if result.returncode != 0:
        raise PileError(f"GitHub search {query!r} failed: {(result.stderr or result.stdout).strip()}")
    return json.loads(result.stdout)["items"]


def marketplace_repos(marketplace: Marketplace) -> list[str]:
    """GitHub repos a marketplace.json lists, in its chosen categories (all when it names none)."""
    clone = sync_clone(marketplace.repo)
    try:
        listing = json.loads(git("-C", str(clone), "show", "origin/HEAD:.claude-plugin/marketplace.json"))
    except (PileError, json.JSONDecodeError) as error:
        raise PileError(f"cannot read {marketplace.repo}'s .claude-plugin/marketplace.json: {error}") from error
    repos = []
    for plugin in listing.get("plugins", []):
        if marketplace.categories and plugin.get("category") not in marketplace.categories:
            continue
        source = plugin.get("source")
        if not isinstance(source, dict):
            continue
        url = source.get("url") or (f"https://github.com/{source['repo']}" if source.get("repo") else "")
        if (match := GITHUB_URL.match(url)) and match.group(1) not in repos:
            repos.append(match.group(1))
    return repos


def tree_check(candidate: Candidate) -> None:
    """Counts SKILL.md files and looks for hooks and agents in a shallow clone that fetches no file contents. Hooks
    and agents count only where Claude Code loads them: a `hooks/` folder (hooks.json or a mod) and `agents/*.md`
    at the repo root, under `.claude/`, or beside a `.claude-plugin/plugin.json`, so `src/hooks/` or `docs/agents/`
    do not. A repo that will not clone is marked unreadable rather than ending the run."""
    path = DISCOVER_CLONES / candidate.repo.replace("/", "_")
    if path.exists():
        shutil.rmtree(path)
    url = f"https://github.com/{candidate.repo}.git"
    try:
        git("clone", "--quiet", "--depth", "1", "--filter=blob:none", "--no-checkout", url, str(path))
        files = git("-C", str(path), "ls-tree", "-r", "--name-only", "HEAD").splitlines()
    except PileError as error:
        lines = str(error).splitlines()
        candidate.unreadable = next((line[line.index("fatal:") :] for line in lines if "fatal:" in line), lines[-1])
        return
    roots = {"", ".claude/"} | {
        name.removesuffix(".claude-plugin/plugin.json") for name in files if name.endswith(".claude-plugin/plugin.json")
    }
    candidate.skills = sum(name == "SKILL.md" or name.endswith("/SKILL.md") for name in files)
    candidate.hooks = any(name.startswith(f"{root}hooks/") for root in roots for name in files)
    candidate.agents = any(
        name.endswith(".md") and name.rsplit("/", 1)[0] + "/" in {f"{root}agents/" for root in roots} for name in files
    )


def _candidate(item: dict, found_by: str) -> Candidate:
    description = " ".join((item.get("description") or "").split())
    return Candidate(item["full_name"], item["stargazers_count"], item["pushed_at"][:10], description, [found_by])


@dataclass
class Found:
    shown: list[Candidate]
    skipped: list[Candidate]
    declined: int
    searches: int
    unchecked: int


def discover(pile_path: Path, limit: int, search=gh_search, check=tree_check, today: date | None = None) -> Found:
    """Repos the [discover] queries and marketplaces find that pile.toml neither tracks nor declined, most stars
    first, each tree-checked until `limit` ship skills, hooks or agents or CHECK_LIMIT have been checked."""
    settings = load_discover(pile_path)
    tracked = {source.repo.lower() for source in load(pile_path).sources}
    since = (today or datetime.now(UTC).date()) - timedelta(days=settings.active_days)
    filters = f"fork:false archived:false pushed:>={since.isoformat()} stars:>={settings.min_stars}"
    found: dict[str, Candidate] = {}
    searches = 0

    def add(item: dict, found_by: str) -> None:
        key = item["full_name"].lower()
        if key in found:
            if found_by not in found[key].found_by:
                found[key].found_by.append(found_by)
        else:
            found[key] = _candidate(item, found_by)

    for query in settings.queries:
        searches += 1
        for item in search(f"{query} {filters}", 100):
            add(item, query)
    for marketplace in settings.marketplaces:
        repos = marketplace_repos(marketplace)
        for start in range(0, len(repos), REPOS_PER_SEARCH):
            batch = " ".join(f"repo:{repo}" for repo in repos[start : start + REPOS_PER_SEARCH])
            searches += 1
            for item in search(f"{batch} {filters}", 100):
                add(item, marketplace.repo)
    declined = sum(key in settings.declined for key in found if key not in tracked)
    ranked = sorted(
        (c for key, c in found.items() if key not in tracked and key not in settings.declined),
        key=lambda c: (-c.stars, c.repo.lower()),
    )
    shown: list[Candidate] = []
    skipped: list[Candidate] = []
    checked = 0
    for candidate in ranked[:CHECK_LIMIT]:
        if len(shown) == limit:
            break
        check(candidate)
        checked += 1
        ships = candidate.skills or candidate.hooks or candidate.agents
        (shown if ships and not candidate.unreadable else skipped).append(candidate)
    return Found(shown, skipped, declined, searches, len(ranked) - checked)


def render_discover(found: Found) -> str:
    lines = [f"{len(found.shown)} untracked repos ship skills, hooks or agents ({found.searches} GitHub searches):"]
    for c in found.shown:
        ships = [f"{c.skills} skills"] + (["hooks"] if c.hooks else []) + (["agents"] if c.agents else [])
        lines.append(f"  {c.repo}  ★{c.stars}  pushed {c.pushed}  {', '.join(ships)}  via {', '.join(c.found_by)}")
        if c.description:
            lines.append(f"    {c.description[:160]}")
        lines.append(f"    read: git -C {DISCOVER_CLONES / c.repo.replace('/', '_')} ls-tree -r --name-only HEAD")
    if empty := [c.repo for c in found.skipped if not c.unreadable]:
        lines.append(f"ship no SKILL.md, hooks or agents: {', '.join(empty)}")
    for c in found.skipped:
        if c.unreadable:
            lines.append(f"could not read {c.repo}: {c.unreadable}")
    if found.unchecked:
        lines.append(f"not checked, fewer stars: {found.unchecked} more (raise --limit to see them)")
    if found.declined:
        lines.append(f"left out {found.declined} declined in [discover.declined]")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pile", description="Track the upstream sources compost was made from.")
    parser.add_argument("--pile", type=Path, default=PILE)
    commands = parser.add_subparsers(dest="command", required=True)
    superseded = commands.add_parser(
        "replaced",
        help="list what compost replaces that is still active here, and installs their marketplace no longer lists",
    )
    superseded.add_argument(
        "--apply", action="store_true", help="disable those plugins, set those skills off, uninstall those installs"
    )
    superseded.add_argument("--keep-orphans", action="store_true", help="with --apply, uninstall nothing")
    superseded.add_argument("--claude-dir", type=Path, default=claude_config.CLAUDE_DIR)
    status = commands.add_parser("status", help="list upstream changes since each input's pin, by compost skill")
    status.add_argument("--references", action="store_true", help="also list changes in the reference sources")
    move = commands.add_parser(
        "advance", help="move SOURCE's pin to COMMIT, the full hash `status` printed (checked to exist upstream)"
    )
    move.add_argument("source")
    move.add_argument("commit")
    find = commands.add_parser(
        "discover", help="find popular, active skill repos pile.toml does not track, from its [discover] table"
    )
    find.add_argument(
        "--limit",
        type=int,
        default=15,
        help="how many candidates that ship skills, hooks or agents to list (default 15)",
    )
    notice = commands.add_parser("notice", help="write NOTICE from pile.toml")
    notice.add_argument("--check", action="store_true", help="exit 1 if NOTICE is out of date instead of writing")
    args = parser.parse_args(argv)
    try:
        if args.command == "replaced":
            print(replaced(args.pile, args.claude_dir, args.apply, args.keep_orphans))
        elif args.command == "status":
            roles = ("input", "reference") if args.references else ("input",)
            print(render_status(drift(load(args.pile).sources, roles)))
        elif args.command == "advance":
            old, new = advance(args.pile, args.source, args.commit)
            print(f"{args.source}: {old[:7]} → {new[:7]}")
        elif args.command == "discover":
            print(render_discover(discover(args.pile, args.limit)))
        else:
            notice_path = args.pile.parent / "NOTICE"
            expected = render_notice(load(args.pile).sources)
            if args.check:
                if not notice_path.exists() or notice_path.read_text() != expected:
                    print(f"{notice_path} is out of date; run `pile.py notice`", file=sys.stderr)
                    return 1
            else:
                notice_path.write_text(expected)
    except (PileError, claude_config.ClaudeConfigError) as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
