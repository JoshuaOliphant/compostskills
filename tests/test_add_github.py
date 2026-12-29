"""`compostskills add owner/repo`, the GitHub upstream adapter, licenses and skill finding."""

import os
import re
import shutil
import subprocess
import unicodedata
from datetime import date
from pathlib import Path

import pytest

from compostskills import license, pending, skills, sources, upstream
from compostskills.context import Context
from compostskills.errors import OK, REFUSED, Refusal
from compostskills.manifest import Manifest
from compostskills.snapshots import for_source
from compostskills.store import Store, snapshot_id
from compostskills.upstream import UpstreamUnreachable, github
from compostskills.upstream.github import GitHubAdapter
from tests.conftest import FILE_UPSTREAMS, OldGit, RunCli, make_skill, tree_state
from tests.fixtures.repos import MIT, commit, git, make_repo

SKILL = "---\nname: x\ndescription: x skill\n---\n# Steps\n"


def adapter(tmp_path: Path, upstreams: Path, **env: str) -> GitHubAdapter:
    return GitHubAdapter(
        tmp_path / "cache",
        f"file://{upstreams}/",
        env={"PATH": os.environ["PATH"]} | FILE_UPSTREAMS | env,
    )


def test_add_a_github_repo_keeps_every_skill_at_its_version(
    run: RunCli, home: Path, upstreams: Path, user_home: Path
) -> None:  # AC-7
    repo = make_repo(
        upstreams,
        "acme/skills",
        {"LICENSE": MIT, "skills/x/SKILL.md": SKILL, "skills/x/run.sh": "echo hi\n"},
        executable={"skills/x/run.sh"},
    )
    version = git(repo, "rev-parse", "HEAD")
    tool_skills = make_skill(user_home / ".claude" / "skills", "mine").parent
    before = tree_state(tool_skills)

    result = run("add", "acme/skills")

    assert result.code == OK, result.err
    m = Manifest.load(home / "pile.toml")
    assert sources.all(m) == [
        sources.Source(
            "acme/skills",
            "github",
            "acme/skills",
            version,
            "MIT",
            "Copyright (c) 2026 Skill Makers",
        )
    ]
    assert re.fullmatch(r"[0-9a-f]{40}", version)
    [record] = for_source(m, "acme/skills")
    assert (record.skill, record.path, record.version) == ("x", "skills/x", version)
    assert re.fullmatch(r"sha256:[0-9a-f]{64}", record.id)
    kept = Store(home).get(record.id)
    assert (kept / "SKILL.md").read_text() == SKILL
    assert os.access(kept / "run.sh", os.X_OK)
    assert tree_state(tool_skills) == before
    assert result.out.splitlines() == [
        f"Added 'acme/skills' from acme/skills at version {version[:12]}, license MIT:",
        f"  x  {record.id}",
    ]
    assert result.err == ""
    copy = home / "cache" / "upstream" / "acme" / "skills" / "copy"
    assert git(copy, "config", "remote.origin.promisor") == "true"  # a blobless copy


def test_a_source_with_no_license_is_added_with_a_warning(
    run: RunCli, home: Path, upstreams: Path
) -> None:  # AC-10
    make_repo(upstreams, "acme/bare", {"x/SKILL.md": SKILL})

    result = run("add", "acme/bare")

    assert result.code == OK, result.err
    [source] = sources.all(Manifest.load(home / "pile.toml"))
    assert (source.license, source.copyright) == ("none found", None)
    assert result.err == (
        "Warning: 'acme/bare' has no license file. You can remix its skills for yourself, "
        "but remixes of it cannot be shared.\n"
    )


def test_a_later_add_reads_the_newest_version(run: RunCli, home: Path, upstreams: Path) -> None:
    repo = make_repo(upstreams, "acme/skills", {"LICENSE": MIT, "x/SKILL.md": SKILL})
    assert run("add", "acme/skills", "--name", "first").code == OK
    newer = commit(repo, {"x/SKILL.md": SKILL + "More.\n"})

    result = run("add", "https://github.com/acme/skills.git", "--name", "second")

    assert result.code == OK, result.err
    m = Manifest.load(home / "pile.toml")
    assert sources.get(m, "second").version == newer
    [record] = for_source(m, "second")
    assert (Store(home).get(record.id) / "SKILL.md").read_text() == SKILL + "More.\n"


def test_a_skill_at_the_top_of_a_repo_takes_the_repo_name(
    run: RunCli, home: Path, upstreams: Path
) -> None:
    make_repo(upstreams, "acme/solo", {"SKILL.md": SKILL, "notes/SKILL.md": SKILL})

    assert run("add", "acme/solo").code == OK

    [record] = for_source(Manifest.load(home / "pile.toml"), "acme/solo")
    assert (record.skill, record.path) == ("solo", ".")


@pytest.mark.parametrize(
    ("files", "message"),
    [
        pytest.param(
            {"README.md": "no skills"},
            "No skills in acme/r: no folder in it holds a SKILL.md. Nothing was added.",
            id="no-skills",
        ),
        pytest.param(
            {"a/x/SKILL.md": SKILL, "b/x/SKILL.md": SKILL},
            "Two skills are both named 'x' (a/x and b/x). Nothing was added.",
            id="same-name-twice",
        ),
    ],
)
def test_a_repo_that_cannot_be_added_changes_nothing(
    run: RunCli, home: Path, upstreams: Path, files: dict[str, str], message: str
) -> None:
    make_repo(upstreams, "acme/r", files)

    result = run("add", "acme/r")

    assert (result.code, result.err) == (REFUSED, message + "\n")
    assert not (home / "pile.toml").exists()


def hold(repo: Path, *paths: str, link: bool = False) -> str:
    """Record a file (or link) at each of `paths`, which this computer's disk may not hold."""
    text = repo / "unlisted"
    text.write_text("x" if link else "Read me.\n")
    blob = git(repo, "hash-object", "-w", str(text))
    text.unlink()
    git(repo, "config", "core.ignorecase", "false")
    git(repo, "config", "core.precomposeunicode", "false")
    for path in paths:
        mode = "120000" if link else "100644"
        git(repo, "update-index", "--add", "--cacheinfo", f"{mode},{blob},{path}")
    git(repo, "commit", "--quiet", "--message", "fixture")
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def one_name(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A disk that takes names differing only in case, or in how an accent is stored, for one."""
    (tmp_path / "case").touch()
    if (tmp_path / "CASE").exists():
        return
    real = github._identity

    def alike(path: Path) -> tuple[int, int] | None:
        return real(path) and (0, hash(unicodedata.normalize("NFC", str(path).casefold())))

    monkeypatch.setattr(github, "_identity", alike)


@pytest.mark.usefixtures("one_name")
@pytest.mark.parametrize(
    ("beside", "link", "names"),
    [
        (["x/skill.md"], False, "both 'x/SKILL.md' and 'x/skill.md'"),
        (["X/skill.md"], False, "both 'X' and 'x'"),
        (["X/other.md"], False, "both 'X' and 'x'"),
        (["X"], False, "both 'X' and 'x'"),
        (["x/Ref", "x/ref/b.md"], False, "both 'x/Ref' and 'x/ref'"),
        (["x/Ref/b.md", "x/ref"], False, "both 'x/Ref' and 'x/ref'"),
        (["x/L", "x/l"], True, "both 'x/L' and 'x/l'"),
        (["x/caf\N{LATIN SMALL LETTER E WITH ACUTE}", "x/cafe\N{COMBINING ACUTE ACCENT}"], False,
         "two names that both read 'x/cafe\N{COMBINING ACUTE ACCENT}'"),
    ],
    ids=["its-instructions", "a-folder-too", "a-folder-with-other-files", "a-file-for-its-folder",
         "a-file-for-a-folder", "a-folder-for-a-file", "links", "accents"],
)  # fmt: skip
def test_a_skill_this_disk_would_change_is_refused(
    run: RunCli, home: Path, upstreams: Path, beside: list[str], link: bool, names: str
) -> None:
    hold(make_repo(upstreams, "acme/r", {"x/SKILL.md": SKILL}), *beside, link=link)

    for _ in range(2):  # the second time the version is already on this computer
        result = run("add", "acme/r")

        assert result.code == REFUSED
        assert result.err == (
            f"Could not read acme/r: this computer's disk can't hold {names}, so a skill would "
            "not come in as it is there. Nothing was added.\n"
        )
        assert not (home / "pile.toml").exists()


@pytest.mark.usefixtures("one_name")
def test_a_skill_whose_folder_gave_way_to_a_file_is_not_passed_over(
    run: RunCli, home: Path, upstreams: Path, tmp_path: Path
) -> None:
    repo = make_repo(upstreams, "acme/r", {"a/SKILL.md": SKILL, "Skills/x/SKILL.md": SKILL})
    mine = make_skill(tmp_path, "mine")
    assert run("add", "acme/r").code == OK
    version = hold(repo, "skills")
    reader = adapter(tmp_path, upstreams)
    reader.cache_dir = home / "cache" / "upstream"
    assert reader.current_version("acme/r") == version
    lost = reader.fetch("acme/r", version) / "Skills"
    if lost.is_dir():  # where the disk hasn't put the file in its place
        shutil.rmtree(lost)
        lost.touch()

    clash = "can't hold both 'Skills' and 'skills'"
    assert clash in run("status").err
    assert clash in run("add", "acme/r", "--name", "again").err
    linked = run("add", "--path", str(mine), "--from", "acme/r/Skills/x", "--name", "linked")
    assert clash in linked.err


def test_a_skill_that_three_names_did_away_with_is_not_passed_over(
    tmp_path: Path, upstreams: Path, one_name: None
) -> None:
    """A file took the place of the first folder, and the last name made a folder there again."""
    repo = make_repo(upstreams, "acme/r", {"a/SKILL.md": SKILL})
    version = hold(repo, "SKILLS/x/SKILL.md", "Skills", "skills/y/SKILL.md")
    reader = adapter(tmp_path, upstreams)
    tree = reader.fetch("acme/r", version)
    shutil.rmtree(tree / "SKILLS" / "x", ignore_errors=True)  # where the disk hasn't done so
    for paths in (None, ["SKILLS/x"]):
        with pytest.raises(UpstreamUnreachable, match="can't hold both 'SKILLS' and "):
            reader.check_whole("acme/r", version, paths)
    reader.check_whole("acme/r", version, ["a", "skills/y"])


@pytest.mark.usefixtures("one_name")
def test_a_skill_reached_through_a_link_is_checked_where_it_is(
    run: RunCli, home: Path, upstreams: Path, tmp_path: Path
) -> None:
    repo = make_repo(upstreams, "acme/r", {"a/x/SKILL.md": SKILL, "b/SKILL.md": SKILL})
    (repo / "to").symlink_to("a")
    commit(repo, {})
    mine = str(make_skill(tmp_path, "mine"))
    hold(repo, "b/skill.md")
    assert run("add", "--path", mine, "--from", "acme/r/to/x").code == OK
    hold(repo, "a/x/skill.md")
    result = run("add", "--path", mine, "--from", "acme/r/to/x", "--name", "two")
    assert "both 'a/x/SKILL.md' and 'a/x/skill.md'" in result.err


@pytest.mark.usefixtures("one_name")
def test_a_link_on_the_way_to_a_skill_that_this_disk_changed_is_refused(
    run: RunCli, upstreams: Path, tmp_path: Path
) -> None:
    repo = make_repo(upstreams, "acme/r", {"x/x/SKILL.md": SKILL, "in/up/SKILL.md": SKILL})
    (repo / "one").symlink_to("in/../Two")
    (repo / "round").symlink_to("round")
    commit(repo, {})
    hold(repo, "Two", "two", link=True)
    mine = str(make_skill(tmp_path, "mine"))
    result = run("add", "--path", mine, "--from", "acme/r/one/x")
    assert "both 'Two' and 'two'" in result.err
    assert "No skill at round" in run("add", "--path", mine, "--from", "acme/r/round").err


@pytest.mark.usefixtures("one_name")
def test_a_skill_at_the_top_is_refused_for_any_clash(run: RunCli, upstreams: Path) -> None:
    hold(make_repo(upstreams, "acme/r", {"SKILL.md": SKILL, "docs/A.md": "A\n"}), "docs/a.md")
    assert "both 'docs/A.md' and 'docs/a.md'" in run("add", "acme/r").err


@pytest.mark.usefixtures("one_name")
def test_an_update_that_is_whole_still_waits_when_a_later_one_is_refused(
    run: RunCli, home: Path, upstreams: Path
) -> None:
    repo = make_repo(upstreams, "acme/r", {"x/SKILL.md": SKILL})
    assert run("add", "acme/r").code == OK
    whole = hold(repo, "x/more.md")
    run("status")
    hold(repo, "x/skill.md")
    assert "can't hold both" in run("status").err
    waiting = pending.get(Manifest.load(home / "pile.toml"), "acme/r")
    assert waiting is not None and waiting.version == whole


@pytest.mark.usefixtures("one_name")
def test_names_that_clash_outside_every_skill_are_no_matter(
    run: RunCli, home: Path, upstreams: Path
) -> None:
    repo = make_repo(upstreams, "acme/r", {"x/SKILL.md": SKILL, "NOTES.md": "Read me.\n"})
    hold(repo, "notes.md", "docs/A.md", "Docs/a.md")
    assert run("add", "acme/r").code == OK


@pytest.mark.usefixtures("one_name")
def test_only_a_skill_that_was_taken_can_stop_its_source(
    run: RunCli, home: Path, upstreams: Path, tmp_path: Path
) -> None:
    repo = make_repo(upstreams, "acme/r", {"x/SKILL.md": SKILL, "y/SKILL.md": SKILL})
    hold(repo, "y/skill.md")
    mine = make_skill(tmp_path, "mine")
    result = run("add", "--path", str(mine), "--from", "acme/r/y")
    assert result.code == REFUSED and "both 'y/SKILL.md' and 'y/skill.md'" in result.err

    assert run("add", "--path", str(mine), "--from", "acme/r/x").code == OK
    hold(repo, "z.md")
    assert run("status").err == ""

    hold(repo, "x/skill.md")
    assert "both 'x/SKILL.md' and 'x/skill.md'" in run("status").err

    git(repo, "update-index", "--force-remove", "x/skill.md")
    git(repo, "commit", "--quiet", "--message", "fixture")
    assert run("status").err == ""


@pytest.mark.usefixtures("one_name")
def test_status_finds_what_an_earlier_release_let_in(
    run: RunCli, home: Path, upstreams: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = make_repo(upstreams, "acme/r", {"x/SKILL.md": SKILL})
    clash = "both 'x/SKILL.md' and 'x/skill.md'"
    with monkeypatch.context() as earlier:
        earlier.setattr(GitHubAdapter, "check_whole", lambda *_: None)
        assert run("add", "acme/r").code == OK
        hold(repo, "x/skill.md")
        run("status")
    assert pending.get(Manifest.load(home / "pile.toml"), "acme/r") is not None

    assert clash in run("status").err
    m = Manifest.load(home / "pile.toml")
    assert pending.get(m, "acme/r") is None

    with monkeypatch.context() as earlier:
        earlier.setattr(GitHubAdapter, "check_whole", lambda *_: None)
        assert run("add", "acme/r", "--name", "changed").code == OK
    said = run("status").err
    assert "changed: Could not read acme/r" in said and said.count(clash) == 2


def test_a_version_whose_list_of_files_cannot_be_read_is_refused(
    tmp_path: Path, upstreams: Path
) -> None:
    make_repo(upstreams, "acme/r", {"x/SKILL.md": SKILL})
    reader = adapter(tmp_path, upstreams)
    reader.check_whole("acme/r", "0" * 40)  # not written out yet, so there is nothing to check
    (tmp_path / "cache" / "acme" / "r" / "versions" / ("0" * 40)).mkdir(parents=True)
    with pytest.raises(UpstreamUnreachable, match="version 000000000000 could not be read"):
        reader.check_whole("acme/r", "0" * 40)


def test_an_unsafe_link_in_a_repo_skill_is_refused(
    run: RunCli, home: Path, upstreams: Path
) -> None:
    repo = make_repo(upstreams, "acme/r", {"x/SKILL.md": SKILL})
    (repo / "x" / "secret").symlink_to("/etc/hostname")
    commit(repo, {})

    result = run("add", "acme/r")

    assert result.code == REFUSED
    assert result.err == (
        "Refused: secret in skill 'x' points outside the skill folder. Nothing was added.\n"
    )
    assert not (home / "pile.toml").exists()


@pytest.mark.parametrize(
    ("argv", "env", "message"),
    [
        pytest.param(
            ("add", "acme/missing"),
            {},
            "Could not read acme/missing: it was not found, or this computer has no access to "
            "it. Nothing was added.",
            id="not-found",
        ),
        pytest.param(
            ("add", "acme/missing"),
            {"PATH": ""},
            "Could not read acme/missing: git is needed to download it and is not installed. "
            "Nothing was added.",
            id="no-git",
        ),
        pytest.param(
            ("add", "acme/a/b"),
            {},
            "'acme/a/b' is not a GitHub repo. Give it as owner/repo, or use --path.",
            id="not-a-repo",
        ),
        pytest.param(
            ("add",),
            {},
            "Give a GitHub repo as owner/repo, or a folder with --path.",
            id="neither",
        ),
        pytest.param(
            ("add", "acme/r", "--path", "."),
            {},
            "Give a GitHub repo or a folder with --path, not both.",
            id="both",
        ),
    ],
)
def test_add_refuses_what_it_cannot_read(
    run: RunCli, home: Path, argv: tuple[str, ...], env: dict[str, str], message: str
) -> None:
    result = run(*argv, env=env)

    assert (result.code, result.err) == (REFUSED, message + "\n")
    assert not (home / "pile.toml").exists()
    assert not (home / "cache" / "upstream" / "acme" / "missing" / "copy").exists()


@pytest.mark.parametrize(
    ("text", "repo"),
    [
        pytest.param("acme/skills", "acme/skills", id="short"),
        pytest.param("acme/skills.git", "acme/skills", id="dot-git"),
        pytest.param("https://github.com/acme/my.skills", "acme/my.skills", id="address"),
        pytest.param("git@github.com:acme/skills.git", "acme/skills", id="ssh-address"),
    ],
)
def test_parse_repo_takes_the_forms_people_paste(text: str, repo: str) -> None:
    assert upstream.parse_repo(text) == repo


@pytest.mark.parametrize("text", ["acme", "acme/..", "-acme/skills", "acme/sk ills", "/skills"])
def test_parse_repo_refuses_anything_else(text: str) -> None:
    with pytest.raises(Refusal, match="is not a GitHub repo"):
        upstream.parse_repo(text)


def test_adapter_for_picks_by_kind(tmp_path: Path) -> None:
    ctx = Context(tmp_path, tmp_path, {}, None, None)  # type: ignore[arg-type]
    local = sources.Source("l", "local", None, None, "unknown", None)
    hub = sources.Source("g", "github", "a/b", None, "MIT", None)

    assert upstream.adapter_for(local, ctx) is None
    found = upstream.adapter_for(hub, ctx)
    assert isinstance(found, GitHubAdapter)
    assert (found.cache_dir, found.base_url) == (
        tmp_path / "cache" / "upstream",
        "https://github.com",
    )


def test_fetch_reuses_a_version_it_already_wrote(tmp_path: Path, upstreams: Path) -> None:
    repo = make_repo(upstreams, "acme/r", {"x/SKILL.md": SKILL})
    version = git(repo, "rev-parse", "HEAD")
    reader = adapter(tmp_path, upstreams)
    tree = reader.fetch("acme/r", version)

    offline = adapter(tmp_path, upstreams, PATH="")

    assert offline.fetch("acme/r", version) == tree
    assert (tree / "x" / "SKILL.md").read_text() == SKILL


def test_a_version_read_out_cannot_be_changed_by_hand(tmp_path: Path, upstreams: Path) -> None:
    repo = make_repo(
        upstreams, "acme/r", {"x/SKILL.md": SKILL, "x/run.sh": "echo\n"}, executable={"x/run.sh"}
    )
    tree = adapter(tmp_path, upstreams).fetch("acme/r", git(repo, "rev-parse", "HEAD"))

    modes = {p.name: p.stat().st_mode & 0o777 for p in (tree / "x").iterdir()}
    assert modes == {"SKILL.md": 0o444, "run.sh": 0o555}


def test_a_version_is_read_out_byte_for_byte_whatever_the_settings(
    tmp_path: Path, upstreams: Path
) -> None:
    files = {".gitattributes": "* text eol=crlf\n", "x/SKILL.md": "a\nb\n", "x/n.txt": "c\n"}
    repo = make_repo(upstreams, "acme/r", files)
    crlf_here = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.autocrlf"}
    reader = adapter(tmp_path, upstreams, **crlf_here, GIT_CONFIG_VALUE_0="true")

    tree = reader.fetch("acme/r", git(repo, "rev-parse", "HEAD"))

    assert (tree / "x" / "SKILL.md").read_bytes() == b"a\nb\n"
    assert (tree / "x" / "n.txt").read_bytes() == b"c\n"


def test_a_version_is_downloaded_in_one_request(tmp_path: Path, upstreams: Path) -> None:
    files = {f"x/{n}.md": f"{n}\n" for n in range(5)} | {"x/SKILL.md": SKILL}
    repo = make_repo(upstreams, "acme/r", files)
    reader = adapter(tmp_path, upstreams)
    version = reader.current_version("acme/r")
    packs = tmp_path / "cache" / "acme" / "r" / "copy" / ".git" / "objects" / "pack"
    before = set(packs.glob("*.pack"))

    reader.fetch("acme/r", version)

    assert version == git(repo, "rev-parse", "HEAD")
    assert len(set(packs.glob("*.pack")) - before) == 1  # one fetch for all six files


def test_a_download_stopped_part_way_leaves_no_copy(
    tmp_path: Path, upstreams: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    copy = tmp_path / "cache" / "acme" / "r" / "copy"

    def hang(args: list[str], **kwargs: object) -> object:
        (copy / ".git").mkdir(parents=True)  # git got this far before it was stopped
        raise subprocess.TimeoutExpired(args, github.TIMEOUT_SECONDS)

    monkeypatch.setattr(github.subprocess, "run", hang)

    with pytest.raises(UpstreamUnreachable, match="no answer in 300 seconds"):
        adapter(tmp_path, upstreams).current_version("acme/r")
    assert not copy.exists()


@pytest.mark.parametrize(
    ("said", "reason"),
    [
        pytest.param(
            "remote: Repository not found.\nfatal: repository 'x' not found",
            github.NOT_FOUND,
            id="not-found",
        ),
        pytest.param(
            "fatal: could not read Username for 'https://github.com': terminal prompts disabled",
            github.NOT_FOUND,
            id="no-sign-in",
        ),
        pytest.param(
            "fatal: unable to access 'x': The requested URL returned error: 403",
            github.NOT_FOUND,
            id="turned-away",
        ),
        pytest.param(
            "fatal: unable to access 'x': Could not resolve host: github.com",
            github.OFFLINE,
            id="no-network",
        ),
        pytest.param(
            "ssh: connect to host github.com port 22: Connection refused",
            github.OFFLINE,
            id="refused-connection",
        ),
        pytest.param(
            "error: RPC failed; curl 56 recv failure\nfatal: early EOF", github.FAILED, id="cut-off"
        ),
    ],
)
def test_a_failed_download_says_why_in_plain_words(said: str, reason: str) -> None:
    assert github._reason(said) == reason


@pytest.mark.parametrize("has_copy", [False, True], ids=["first-download", "refresh"])
def test_a_failed_download_is_reported_with_its_reason(
    tmp_path: Path, upstreams: Path, monkeypatch: pytest.MonkeyPatch, has_copy: bool
) -> None:
    if has_copy:
        (tmp_path / "cache" / "acme" / "r" / "copy" / ".git").mkdir(parents=True)

    def offline(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess([], 128, b"", b"fatal: Could not resolve host: x")

    monkeypatch.setattr(github.subprocess, "run", offline)

    with pytest.raises(UpstreamUnreachable) as raised:
        adapter(tmp_path, upstreams).current_version("acme/r")
    assert raised.value.message == f"Could not read acme/r: {github.OFFLINE}."


def test_fetch_downloads_a_version_newer_than_its_copy(tmp_path: Path, upstreams: Path) -> None:
    repo = make_repo(upstreams, "acme/r", {"x/SKILL.md": SKILL})
    reader = adapter(tmp_path, upstreams)
    reader.current_version("acme/r")
    newer = commit(repo, {"x/SKILL.md": "new\n"})

    assert (reader.fetch("acme/r", newer) / "x" / "SKILL.md").read_text() == "new\n"


@pytest.mark.parametrize(
    ("version", "reason"),
    [
        pytest.param("abc", "'abc' is not a full version", id="short"),
        pytest.param("0" * 40, f"it has no version {'0' * 12}", id="unknown"),
    ],
)
def test_fetch_refuses_a_version_it_cannot_find(
    tmp_path: Path, upstreams: Path, version: str, reason: str
) -> None:
    make_repo(upstreams, "acme/r", {"x/SKILL.md": SKILL})

    with pytest.raises(UpstreamUnreachable) as caught:
        adapter(tmp_path, upstreams).fetch("acme/r", version)

    assert caught.value.reason == reason


def test_an_empty_repo_has_no_version(tmp_path: Path, upstreams: Path) -> None:
    repo = upstreams / "acme" / "empty.git"
    repo.mkdir(parents=True)
    git(repo, "init", "--quiet")

    with pytest.raises(UpstreamUnreachable, match="it has nothing in it yet"):
        adapter(tmp_path, upstreams).current_version("acme/empty")


def test_the_newest_version_by_a_day_follows_the_repos_main_line(
    tmp_path: Path, upstreams: Path
) -> None:  # OLI-511 AC-2
    repo = make_repo(upstreams, "acme/r", {"x/SKILL.md": SKILL}, when="2026-11-20T12:00:00Z")
    first = git(repo, "rev-parse", "HEAD")
    # Work dated 22 November that reached the main line only on 1 December.
    git(repo, "checkout", "--quiet", "-b", "aside")
    commit(repo, {"x/extra.md": "aside\n"}, when="2026-11-22T12:00:00Z")
    git(repo, "checkout", "--quiet", "main")
    joined = {
        "GIT_AUTHOR_DATE": "2026-12-01T12:00:00Z",
        "GIT_COMMITTER_DATE": "2026-12-01T12:00:00Z",
    }
    git(repo, "merge", "--quiet", "--no-ff", "--message", "fixture", "aside", env=joined)
    newest = git(repo, "rev-parse", "HEAD")
    reader = adapter(tmp_path, upstreams)

    assert reader.version_on("acme/r", date(2026, 11, 19)) is None
    assert reader.version_on("acme/r", date(2026, 11, 24)) == first
    assert reader.version_on("acme/r", date(2026, 12, 1)) == newest


def test_an_empty_repo_has_no_version_by_any_day(tmp_path: Path, upstreams: Path) -> None:
    repo = upstreams / "acme" / "empty.git"
    repo.mkdir(parents=True)
    git(repo, "init", "--quiet")

    with pytest.raises(UpstreamUnreachable, match="it has nothing in it yet"):
        adapter(tmp_path, upstreams).version_on("acme/empty", date(2026, 11, 24))


def test_a_repo_that_goes_away_is_reported(tmp_path: Path, upstreams: Path) -> None:
    make_repo(upstreams, "acme/r", {"x/SKILL.md": SKILL})
    reader = adapter(tmp_path, upstreams)
    reader.current_version("acme/r")
    (upstreams / "acme" / "r.git").rename(upstreams / "acme" / "gone.git")

    with pytest.raises(UpstreamUnreachable, match="this computer has no access to it"):
        reader.current_version("acme/r")


def test_scraps_of_a_stopped_download_are_cleared(tmp_path: Path, upstreams: Path) -> None:
    make_repo(upstreams, "acme/r", {"x/SKILL.md": SKILL})
    scraps = tmp_path / "cache" / "acme" / "r" / "copy"
    scraps.mkdir(parents=True)
    (scraps / "half").write_text("")

    assert adapter(tmp_path, upstreams).current_version("acme/r")
    assert not (scraps / "half").exists()


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        pytest.param(subprocess.TimeoutExpired("git", 1), "no answer in 300 seconds", id="timeout"),
        pytest.param(
            PermissionError(13, "Permission denied"),
            "git could not be run (Permission denied)",
            id="cannot-run",
        ),
    ],
)
def test_git_that_hangs_or_cannot_start_is_reported(
    tmp_path: Path, upstreams: Path, monkeypatch: pytest.MonkeyPatch, error: Exception, reason: str
) -> None:
    def fail(*args: object, **kwargs: object) -> None:
        raise error

    monkeypatch.setattr(github.subprocess, "run", fail)

    with pytest.raises(UpstreamUnreachable) as caught:
        adapter(tmp_path, upstreams).current_version("acme/r")

    assert caught.value.reason == reason


@pytest.mark.parametrize("linked", [False, True], ids=["repo", "from"])
def test_a_git_too_old_to_bring_a_skill_in_is_named(
    run: RunCli, home: Path, upstreams: Path, tmp_path: Path, old_git: OldGit, linked: bool
) -> None:  # OLI-467 AC-1, AC-2
    make_repo(upstreams, "acme/skills", {"LICENSE": MIT, "x/SKILL.md": SKILL})
    mine = make_skill(tmp_path / "mine", "x")
    argv = ["--path", str(mine), "--from", "acme/skills/x"] if linked else ["acme/skills"]

    result = run("add", *argv, env=old_git.env)

    assert (result.code, result.out) == (REFUSED, "")
    assert result.err == (
        "This computer's git is version 2.34.1, and reading skills from GitHub needs git 2.41 or "
        "newer. Update git, then try again. Nothing was changed.\n"
    )
    assert old_git.times_asked() == 1
    assert [p.name for p in home.iterdir()] == ["cache"]  # nothing recorded, nothing kept


@pytest.mark.parametrize(
    "said",
    [
        pytest.param("boom", id="any-failure"),
        pytest.param(
            "error: unable to create file unknown option: File name too long",
            id="a-file-named-like-an-old-gits-complaint",
        ),
    ],
)
def test_a_version_that_cannot_be_written_out_is_reported(
    tmp_path: Path, upstreams: Path, monkeypatch: pytest.MonkeyPatch, said: str
) -> None:
    repo = make_repo(upstreams, "acme/r", {"x/SKILL.md": SKILL})
    version = git(repo, "rev-parse", "HEAD")
    reader = adapter(tmp_path, upstreams)
    real = reader._git

    def no_checkout(repo: str, *args: str, **kwargs: object) -> str:
        if "read-tree" in args:
            raise github._GitFailed(said)
        return real(repo, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(reader, "_git", no_checkout)

    with pytest.raises(UpstreamUnreachable, match=f"version {version[:12]} could not be read"):
        reader.fetch("acme/r", version)
    assert [p.name for p in (tmp_path / "cache" / "acme" / "r" / "versions").iterdir()] == []


def test_two_runs_writing_the_same_version_share_it(
    tmp_path: Path, upstreams: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = make_repo(upstreams, "acme/r", {"x/SKILL.md": SKILL})
    version = git(repo, "rev-parse", "HEAD")
    reader = adapter(tmp_path, upstreams)
    real_rename = Path.rename

    def other_run_first(self: Path, target: Path) -> Path:
        real_rename(self, target)  # the other run's tree lands first
        raise FileExistsError(target)

    monkeypatch.setattr(Path, "rename", other_run_first)
    tree = reader.fetch("acme/r", version)

    assert (tree / "x" / "SKILL.md").read_text() == SKILL
    assert sorted(p.name for p in tree.parent.iterdir()) == [version]


def test_a_failed_move_into_place_is_not_hidden(
    tmp_path: Path, upstreams: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = make_repo(upstreams, "acme/r", {"x/SKILL.md": SKILL})
    version = git(repo, "rev-parse", "HEAD")

    def fail(self: Path, target: Path) -> Path:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Path, "rename", fail)

    with pytest.raises(UpstreamUnreachable) as raised:
        adapter(tmp_path, upstreams).fetch("acme/r", version)
    assert raised.value.reason == (
        f"version {version[:12]} could not be saved on this computer (No space left on device)"
    )


def test_find_lists_every_skill_folder(tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    make_skill(tree / "skills", "a")
    make_skill(tree / "skills" / "a" / "examples", "inner")  # part of skill a
    make_skill(tree / ".claude" / "skills", "b")
    make_skill(tree / ".git", "never")
    outside = make_skill(tmp_path / "outside", "linked")
    (tree / "skills" / "linked").symlink_to(outside)
    (tree / "deep").symlink_to(tmp_path / "outside")  # a linked folder is not searched

    assert skills.find(tree) == [
        tree / ".claude" / "skills" / "b",
        tree / "skills" / "a",
        tree / "skills" / "linked",
    ]


def test_find_refuses_a_folder_it_cannot_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_skill(tmp_path / "tree" / "skills", "a")

    tree = tmp_path / "tree"
    scandir = os.scandir

    def unreadable(path: str) -> object:
        if Path(path) == blocked:
            raise PermissionError(13, "Permission denied", path)
        return scandir(path)

    monkeypatch.setattr(os, "scandir", unreadable)

    blocked = tree / "skills"
    with pytest.raises(Refusal) as raised:
        skills.find(tree)
    assert raised.value.message == "Refused: skills could not be read. Nothing was added."

    blocked = tree
    with pytest.raises(Refusal) as raised:
        skills.find(tree)
    assert raised.value.message == "Refused: the folder could not be read. Nothing was added."


LICENSES = Path(__file__).parent / "fixtures" / "licenses"  # verbatim, as the licenses allow
APACHE = "Apache License\nVersion 2.0, January 2004\n\nCopyright [yyyy] [name of copyright owner]\n"
GPL3 = (
    "GNU GENERAL PUBLIC LICENSE\nVersion 3, 29 June 2007\n"
    "Copyright (C) 2007 Free Software Foundation\n"
)


@pytest.mark.parametrize(
    ("file_name", "text", "expected"),
    [
        pytest.param("LICENSE", MIT, ("MIT", "Copyright (c) 2026 Skill Makers"), id="mit"),
        pytest.param("LICENSE.md", APACHE, ("Apache-2.0", None), id="apache-placeholder"),
        pytest.param("COPYING", GPL3, ("GPL-3.0", None), id="gpl3-fsf-line"),
        pytest.param(
            "license",
            "GNU LESSER GENERAL PUBLIC LICENSE\nVersion 2.1, February 1999\n",
            ("LGPL-2.1", None),
            id="lgpl-lowercase-name",
        ),
        pytest.param(
            "LICENSE.txt",
            "Redistribution and use in source and binary forms ...\nNeither the name of\n"
            "© 2025 Someone\n",
            ("BSD-3-Clause", "© 2025 Someone"),
            id="bsd3-symbol",
        ),
        pytest.param(
            "LICENSE",
            "Redistribution and use in source and binary forms,\nwith or without",
            ("BSD-2-Clause", None),
            id="bsd2",
        ),
        pytest.param(
            "LICENSE",
            "Attribution 4.0 International\nCopyright and Similar Rights means\nCopyright 2026 S\n",
            ("CC-BY-4.0", "Copyright 2026 S"),
            id="cc-by-prose-skipped",
        ),
        pytest.param("LICENCE", MIT, ("MIT", "Copyright (c) 2026 Skill Makers"), id="licence"),
        pytest.param("copying.txt", GPL3, ("GPL-3.0", None), id="copying-txt"),
        *(
            pytest.param(
                "LICENSE", (LICENSES / name).read_text(), (expected, None), id=f"real-{name}"
            )
            for name, expected in [
                ("GPL-3", "GPL-3.0"),  # names the Affero and Lesser licenses further down
                ("LGPL-2.1", "LGPL-2.1"),  # names the GPL throughout
                ("Apache-2.0", "Apache-2.0"),  # has a line starting "copyright notice that"
            ]
        ),
        *(
            pytest.param("LICENSE", text, (name, None), id=name)
            for name, text in [
                ("AGPL-3.0", "GNU AFFERO GENERAL PUBLIC LICENSE\nVersion 3, 19 November 2007"),
                ("LGPL-3.0", "GNU LESSER GENERAL PUBLIC LICENSE\nVersion 3, 29 June 2007"),
                ("GPL-2.0", "GNU GENERAL PUBLIC LICENSE\nVersion 2, June 1991"),
                ("MPL-2.0", "Mozilla Public License Version 2.0"),
                ("CC0-1.0", "Creative Commons Legal Code\n\nCC0 1.0 Universal"),
                ("CC-BY-SA-4.0", "Attribution-ShareAlike 4.0 International"),
                (
                    "Unlicense",
                    "This is free and unencumbered software released into the public domain.",
                ),
                ("ISC", "Permission to use, copy, modify, and/or distribute this software for any"),
            ]
        ),
        pytest.param(
            "LICENSE", "All rights reserved.\n", ("unrecognized (see LICENSE)", None), id="other"
        ),
        *(  # OLI-516 AC-8: a file that only names MIT, as GitHub's own detector finds no license
            pytest.param(
                "LICENSE",
                f"{title}\n\nCopyright (c) 2026 Acme\n",
                ("MIT (by name only)", "Copyright (c) 2026 Acme"),
                id=f"mit-by-name-{title}",
            )
            for title in ("MIT License", "The MIT License", "The MIT License (MIT)", "MIT")
        ),
        pytest.param(  # OLI-516 AC-10
            "LICENSE",
            "Apache License\nCopyright 2026 Acme\n",
            ("unrecognized (see LICENSE)", "Copyright 2026 Acme"),
            id="another-license-by-name",
        ),
        pytest.param(
            "LICENSE",
            "MIT License\nUse it for good, not evil.\n",
            ("unrecognized (see LICENSE)", None),
            id="mit-title-with-other-terms",
        ),
    ],
)
def test_detect_names_the_license_and_its_copyright_line(
    tmp_path: Path, file_name: str, text: str, expected: tuple[str, str | None]
) -> None:
    (tmp_path / file_name).write_text(text)

    assert license.detect(tmp_path) == expected


def test_detect_names_every_license_of_a_repo_with_several(tmp_path: Path) -> None:
    (tmp_path / "LICENSE-APACHE").write_text(APACHE)
    (tmp_path / "LICENSE-MIT").write_text(MIT)
    (tmp_path / "UNLICENSE").write_text(MIT.replace("Skill Makers", "Others"))  # named once

    assert license.detect(tmp_path) == ("Apache-2.0 and MIT", "Copyright (c) 2026 Skill Makers")


def test_detect_finds_none_without_a_plain_license_file(tmp_path: Path) -> None:
    (tmp_path / "elsewhere").write_text(MIT)
    (tmp_path / "LICENSE").symlink_to(tmp_path / "elsewhere")  # could point anywhere

    assert license.detect(tmp_path) == ("none found", None)
    assert license.detect(tmp_path / "missing") == ("none found", None)


def test_a_local_folder_takes_skills_from_any_depth(
    run: RunCli, home: Path, tmp_path: Path
) -> None:
    pack = tmp_path / "pack"
    deep = make_skill(pack / "group", "deep")

    assert run("add", "--path", str(pack)).code == OK

    [record] = for_source(Manifest.load(home / "pile.toml"), "pack")
    assert (record.skill, record.path, record.id) == ("deep", "group/deep", snapshot_id(deep))


def test_a_repo_git_is_pointed_at_from_outside_is_left_alone(
    tmp_path: Path, upstreams: Path
) -> None:  # a git hook exports GIT_DIR for its own repo; the download must not use it
    repo = make_repo(upstreams, "acme/r", {"x/SKILL.md": SKILL})
    mine = make_repo(tmp_path / "work", "me/project", {"README.md": "Mine.\n"})
    outside = {"GIT_DIR": str(mine / ".git"), "GIT_WORK_TREE": str(mine)}

    found = adapter(tmp_path, upstreams, **outside).current_version("acme/r")

    assert found == git(repo, "rev-parse", "HEAD")
    assert git(mine, "remote") == ""


@pytest.mark.parametrize("repo", ["acme/skills/extra", "../evil", "acme/.."])
def test_a_repo_that_is_not_owner_slash_name_is_refused(
    tmp_path: Path, upstreams: Path, repo: str
) -> None:  # the manifest can be edited by hand; nothing may land outside the cache
    with pytest.raises(Refusal, match="is not a GitHub repo"):
        adapter(tmp_path, upstreams).current_version(repo)

    assert not (tmp_path / "evil").exists()


@pytest.mark.parametrize("zone", ["UTC", "Asia/Tokyo", "America/Los_Angeles"])
def test_a_day_is_the_whole_day_in_utc_on_any_computer(
    tmp_path: Path, upstreams: Path, zone: str
) -> None:  # OLI-511 AC-2
    repo = make_repo(upstreams, "acme/r", {"x/SKILL.md": SKILL}, when="2026-11-20T23:30:00Z")
    late = git(repo, "rev-parse", "HEAD")
    early_next = commit(repo, {"x/SKILL.md": "new\n"}, when="2026-11-21T00:30:00Z")
    reader = adapter(tmp_path, upstreams, TZ=zone)

    assert reader.version_on("acme/r", date(2026, 11, 19)) is None
    assert reader.version_on("acme/r", date(2026, 11, 20)) == late
    assert reader.version_on("acme/r", date(2026, 11, 21)) == early_next
