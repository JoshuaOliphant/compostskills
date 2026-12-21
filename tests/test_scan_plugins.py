"""`compostskills scan` on the skills inside installed Claude Code plugins, and `scan --json`."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from compostskills.errors import OK
from compostskills.tools import claude_plugins
from compostskills.tools.claude_plugins import entry_origin, github_repo
from tests.conftest import RunCli, make_skill

FAKE_CLAUDE = Path(__file__).parent / "fixtures" / "fake_claude"


@dataclass
class Plugins:
    """A fake `claude` on PATH that lists the plugins and marketplaces set up here."""

    root: Path
    plugins: list[dict[str, Any]]
    marketplaces: list[dict[str, Any]]

    def marketplace(self, name: str, record: dict[str, Any], catalog: Any) -> Path:
        clone = self.root / "marketplaces" / name
        (clone / ".claude-plugin").mkdir(parents=True)
        (clone / ".claude-plugin" / "marketplace.json").write_text(json.dumps(catalog))
        self.marketplaces.append({"name": name, **record, "installLocation": str(clone)})
        return clone

    def install(self, plugin_id: str, *skills: str, enabled: bool = True) -> Path:
        install = self.root / "cache" / plugin_id
        for skill in skills:
            make_skill(install / "skills", skill)
        self.plugins.append(
            {"id": plugin_id, "scope": "user", "enabled": enabled, "installPath": str(install)}
        )
        return install

    def env(self, **extra: str) -> dict[str, str]:
        plugins, marketplaces = self.root / "plugins.json", self.root / "marketplaces.json"
        plugins.write_text(json.dumps(self.plugins))
        marketplaces.write_text(json.dumps(self.marketplaces))
        return {
            "PATH": f"{FAKE_CLAUDE}:/usr/bin:/bin",
            "FAKE_CLAUDE_PLUGINS": str(plugins),
            "FAKE_CLAUDE_MARKETPLACES": str(marketplaces),
        } | extra


@pytest.fixture
def plugins(tmp_path: Path) -> Plugins:
    root = tmp_path / "claude-plugins"
    root.mkdir()
    return Plugins(root, [], [])


def test_plugin_skills_show_their_origin_from_the_catalog_entry(
    run_cli: RunCli, plugins: Plugins
) -> None:  # AC-3
    plugins.marketplace(
        "mk",
        {"source": "github", "repo": "owner/repo"},
        {
            "plugins": [
                {"name": "p", "source": "./plugins/p"},
                {"name": "far", "source": {"source": "github", "repo": "other/far"}},
            ]
        },
    )
    plugins.install("p@mk", "s1", "s2")
    plugins.install("far@mk", "s3")
    plugins.install("web@synced", "s4")  # no marketplace copy to read: origin unknown

    result = run_cli("scan", env=plugins.env())

    assert result.code == OK
    lines = result.out.splitlines()
    assert "s1  [Claude Code, plugin p]  origin: owner/repo/plugins/p/skills/s1" in lines
    assert "s2  [Claude Code, plugin p]  origin: owner/repo/plugins/p/skills/s2" in lines
    assert "s3  [Claude Code, plugin far]  origin: other/far/skills/s3" in lines
    assert "s4  [Claude Code, plugin web]  origin: unknown" in lines
    assert "could not be read" not in result.out


@pytest.mark.parametrize(
    ("entry", "marketplace_repo", "plugin_root", "origin"),
    [
        ({"source": "./plugins/p"}, "o/r", "", "o/r/plugins/p"),
        ({"source": "."}, "o/r", "", "o/r"),
        ({"source": "./"}, "o/r", "", "o/r"),
        ({"source": "p"}, "o/r", "./plugins", "o/r/plugins/p"),
        ({"source": "./p"}, "o/r", "./plugins", "o/r/p"),
        ({"source": "team-a/p"}, "o/r", "./plugins", None),
        ({"source": "./../outside"}, "o/r", "", None),
        ({"source": "./plugins/p"}, None, "", None),
        ({"source": {"source": "github", "repo": "x/y"}}, "o/r", "", "x/y"),
        ({"source": {"source": "url", "url": "https://github.com/x/y.git"}}, "o/r", "", "x/y"),
        ({"source": {"source": "url", "url": "https://gitlab.com/x/y.git"}}, "o/r", "", None),
        (
            {"source": {"source": "git-subdir", "url": "x/mono", "path": "tools/p"}},
            "o/r",
            "",
            "x/mono/tools/p",
        ),
        (
            {"source": {"source": "git-subdir", "url": "https://github.com/x/mono", "path": "p"}},
            "o/r",
            "",
            "x/mono/p",
        ),
        ({"source": {"source": "git-subdir", "url": "x/mono"}}, "o/r", "", "x/mono"),
        ({"source": {"source": "git-subdir", "url": "x/mono", "path": "../p"}}, "o/r", "", None),
        ({"source": {"source": "npm", "package": "@x/y"}}, "o/r", "", None),
        ({}, "o/r", "", None),
    ],
    ids=[
        "relative-folder-inside-marketplace",
        "marketplace-root-as-dot",
        "marketplace-root-as-dot-slash",
        "bare-name-under-plugin-root",
        "dot-path-ignores-plugin-root",
        "slash-path-without-dot-is-invalid",
        "folder-outside-marketplace",
        "marketplace-not-on-github",
        "github-source-elsewhere",
        "github-url-source",
        "non-github-url-source",
        "git-subdir-shorthand",
        "git-subdir-github-url",
        "git-subdir-without-path",
        "git-subdir-outside-repo",
        "npm-source",
        "no-source",
    ],
)
def test_a_catalog_entry_resolves_to_its_origin_folder(
    entry: dict[str, Any], marketplace_repo: str | None, plugin_root: str, origin: str | None
) -> None:  # AC-3
    assert entry_origin(entry, marketplace_repo, plugin_root) == origin


@pytest.mark.parametrize(
    ("url", "repo"),
    [
        ("https://github.com/o/r", "o/r"),
        ("https://github.com/o/r.git", "o/r"),
        ("git@github.com:o/r.git", "o/r"),
        ("https://example.com/o/r", None),
    ],
)
def test_github_addresses_give_owner_and_repo(url: str, repo: str | None) -> None:
    assert github_repo(url) == repo


@pytest.mark.parametrize(
    ("record", "catalog"),
    [
        (
            {"source": "git", "url": "https://github.com/owner/repo.git"},
            {"plugins": [{"name": "p", "source": "./p"}]},
        ),
        (
            {"source": "directory", "path": "/somewhere"},
            {"plugins": [{"name": "p", "source": "./p"}]},
        ),
        ({"source": "github", "repo": "owner/repo"}, "not a catalog"),
        (
            {"source": "github", "repo": "owner/repo"},
            {"plugins": "nope", "metadata": {"pluginRoot": 3}},
        ),
    ],
    ids=[
        "marketplace-from-github-url",
        "marketplace-not-on-github",
        "catalog-not-an-object",
        "catalog-without-plugin-list",
    ],
)
def test_marketplace_records_and_catalogs_of_every_shape(
    run_cli: RunCli, plugins: Plugins, record: dict[str, Any], catalog: Any
) -> None:  # AC-3
    plugins.marketplace("mk", record, catalog)
    plugins.install("p@mk", "s1")

    result = run_cli("scan", env=plugins.env())

    expected = "owner/repo/p/skills/s1" if record.get("url") else "unknown"
    assert f"s1  [Claude Code, plugin p]  origin: {expected}" in result.out.splitlines()


def test_unreadable_catalogs_and_odd_records_leave_origins_unknown(
    run_cli: RunCli, plugins: Plugins
) -> None:
    clone = plugins.marketplace("broken", {"source": "github", "repo": "o/r"}, {})
    (clone / ".claude-plugin" / "marketplace.json").write_text("{not json")
    plugins.marketplaces.append({"name": "nowhere", "source": "github", "repo": "o/r"})
    plugins.marketplaces.append({"installLocation": "/x"})  # no name: skipped
    plugins.install("a@broken", "s1")
    plugins.install("b@nowhere", "s2")
    plugins.plugins.append({"id": "c@broken"})  # no install path: skipped
    plugins.plugins.append(plugins.plugins[0])  # listed twice: shown once

    result = run_cli("scan", env=plugins.env())

    lines = result.out.splitlines()
    assert lines.count("s1  [Claude Code, plugin a]  origin: unknown") == 1
    assert "s2  [Claude Code, plugin b]  origin: unknown" in lines


def test_scan_without_the_claude_cli_lists_the_rest_and_says_why(
    run_cli: RunCli, user_home: Path
) -> None:  # AC-4
    make_skill(user_home / ".claude" / "skills", "alpha")

    result = run_cli("scan")  # run_cli's PATH is empty

    assert result.code == OK
    assert result.out.splitlines() == ["alpha  [Claude Code, personal]  origin: unknown"]
    assert result.err.splitlines() == [
        "Plugin skills could not be read: the Claude Code CLI (claude) was not found."
    ]


@pytest.mark.parametrize(
    ("fail", "plugins_json", "reason"),
    [
        ("boom\nsecond line", "[]", "claude plugin list failed: boom."),
        (" ", "[]", "claude plugin list failed: no message."),
        ("", "{not json", "claude plugin list printed no JSON"),
        ("", '{"id": "p@mk"}', "claude plugin list did not print a list"),
        ("", '[{"id": "caf\xe9@mk"}]', "claude plugin list could not be run: 'utf-8' codec"),
    ],
    ids=[
        "cli-fails-first-line-only",
        "cli-fails-silently",
        "cli-prints-no-json",
        "cli-prints-no-list",
        "cli-prints-not-utf8",
    ],
)
def test_a_failing_claude_cli_is_a_note_not_a_crash(
    run_cli: RunCli, plugins: Plugins, fail: str, plugins_json: str, reason: str
) -> None:
    env = plugins.env(FAKE_CLAUDE_FAIL=fail)
    Path(env["FAKE_CLAUDE_PLUGINS"]).write_bytes(plugins_json.encode("latin-1"))

    result = run_cli("scan", env=env)

    assert result.code == OK
    assert "could not be read" not in result.out
    assert result.err.startswith(f"Plugin skills could not be read: {reason}")
    assert len(result.err.splitlines()) == 1


def test_a_claude_cli_that_hangs_is_given_up_on(
    run_cli: RunCli, plugins: Plugins, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(claude_plugins, "TIMEOUT_SECONDS", 0.2)

    result = run_cli("scan", env=plugins.env(FAKE_CLAUDE_HANG="30"))

    assert result.code == OK
    assert result.err == (
        "Plugin skills could not be read: claude plugin list gave no answer in 0.2 seconds.\n"
    )


def test_a_claude_command_that_cannot_start_is_a_note(
    run_cli: RunCli, plugins: Plugins, tmp_path: Path
) -> None:
    broken = tmp_path / "broken-bin"
    broken.mkdir()
    (broken / "claude").write_bytes(b"\x00\x01 not a program")
    (broken / "claude").chmod(0o755)

    result = run_cli("scan", env=plugins.env(PATH=f"{broken}:/usr/bin:/bin"))

    assert result.code == OK
    assert result.err.startswith(
        "Plugin skills could not be read: claude plugin list could not be run:"
    )


def test_a_turned_off_plugin_shows_no_skills(run_cli: RunCli, plugins: Plugins) -> None:
    plugins.install("on@mk", "kept")
    plugins.install("off@mk", "hidden", enabled=False)

    result = run_cli("scan", env=plugins.env())

    assert "kept  [Claude Code, plugin on]  origin: unknown" in result.out.splitlines()
    assert "hidden" not in result.out


def test_a_folder_that_cannot_be_read_is_a_note_not_a_crash(
    run_cli: RunCli, plugins: Plugins, user_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_skill(user_home / ".claude" / "skills", "mine")
    plugins.install("ok@mk", "kept")
    locked = plugins.install("locked@mk", "hidden") / "skills"
    personal = user_home / ".claude" / "skills"
    iterdir = Path.iterdir

    def refuse(path: Path):
        if path in blocked:
            raise PermissionError(13, "Permission denied", str(path))
        return iterdir(path)

    monkeypatch.setattr(Path, "iterdir", refuse)

    blocked = {locked}
    result = run_cli("scan", env=plugins.env())
    assert result.code == OK
    assert "kept  [Claude Code, plugin ok]  origin: unknown" in result.out.splitlines()
    assert f"Plugin locked's skills could not be read ({locked})." in result.err.splitlines()

    blocked = {personal}
    result = run_cli("scan", env=plugins.env())
    assert result.code == OK
    assert "kept  [Claude Code, plugin ok]  origin: unknown" in result.out.splitlines()
    assert f"Claude Code, personal could not be read ({personal})." in result.err.splitlines()


def test_scan_json_is_one_document_on_stdout(
    run_cli: RunCli, plugins: Plugins, user_home: Path
) -> None:  # AC-6
    plugins.marketplace(
        "mk",
        {"source": "github", "repo": "owner/repo"},
        {"plugins": [{"name": "p", "source": "./plugins/p"}]},
    )
    install = plugins.install("p@mk", "s1")
    make_skill(user_home / ".claude" / "skills", "alpha")

    result = run_cli("scan", "--json", env=plugins.env())

    assert result.code == OK
    assert json.loads(result.out) == {
        "skills": [
            {
                "name": "alpha",
                "tool": "Claude Code",
                "place": "Claude Code, personal",
                "path": str(user_home / ".claude" / "skills" / "alpha"),
                "origin": None,
            },
            {
                "name": "s1",
                "tool": "Claude Code",
                "place": "Claude Code, plugin p",
                "path": str(install / "skills" / "s1"),
                "origin": "owner/repo/plugins/p/skills/s1",
            },
        ],
        "notes": [],
    }


def test_scan_json_carries_notes_when_plugins_cannot_be_read(run_cli: RunCli) -> None:  # AC-6
    result = run_cli("scan", "--json")

    assert json.loads(result.out)["notes"] == [
        "Plugin skills could not be read: the Claude Code CLI (claude) was not found."
    ]


def test_a_plugin_installed_twice_is_told_apart_and_noted(
    run_cli: RunCli, plugins: Plugins
) -> None:  # OLI-611 AC-2
    plugins.install("compost@oliphant-plugins", "spec")
    plugins.install("compost@compost", "spec")
    plugins.plugins[-1]["scope"] = "project"
    plugins.install("other@m", "solo")

    result = run_cli("scan", env=plugins.env())

    lines = result.out.splitlines()
    assert "spec  [Claude Code, plugin compost@oliphant-plugins]  origin: unknown" in lines
    assert "spec  [Claude Code, plugin compost@compost, project scope]  origin: unknown" in lines
    assert "solo  [Claude Code, plugin other]  origin: unknown" in lines
    assert (
        "Plugin compost is installed 2 times (compost@oliphant-plugins; compost@compost, "
        "project scope), and Claude Code loads the skills of each."
    ) in result.err.splitlines()
