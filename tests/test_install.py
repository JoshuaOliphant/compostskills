"""`compostskills install`: a remix written into Claude Code's skills, with NOTICE and marker."""

import json
import os
import shutil
import stat
import tempfile
from pathlib import Path

import pytest

from compostskills import installs, notice
from compostskills.errors import OK, REFUSED
from compostskills.manifest import Manifest
from compostskills.sources import Source
from compostskills.store import Store, UnsafePath, snapshot_id
from tests.conftest import RunCli, make_skill
from tests.fixtures.repos import MIT, git, make_repo

SKILL_X = "---\nname: x\ndescription: x skill\n---\nRead me first.\n# Steps\nDo it.\n"
MARKER = ".compostskills.json"


def run_sh(upstreams: Path) -> str:
    """A script that leaves a trace beside the test's folders if anything ever runs it."""
    return f'touch "{upstreams.parent / "ran"}"\n'


HEADER = [
    "This skill is made from other people's skills, reworked. Each source below keeps its",
    "license; their copyright notices apply to the parts of this skill derived from them.",
    "",
]


def ok(run: RunCli, *argv: str) -> str:
    result = run(*argv)
    assert result.code == OK, result.err
    assert result.err == ""
    return result.out


def everything(folder: Path) -> list[tuple[str, bytes | None, bool]]:
    """Every file and folder under `folder`: path, bytes (None for a folder), can it run."""
    found = []
    for path in sorted(folder.rglob("*")):
        is_file = path.is_file() and not path.is_symlink()
        runs = is_file and bool(path.stat().st_mode & stat.S_IXUSR)
        found.append(
            (path.relative_to(folder).as_posix(), path.read_bytes() if is_file else None, runs)
        )
    return found


def without_install_files(folder: Path) -> list[tuple[str, bytes | None, bool]]:
    return [entry for entry in everything(folder) if entry[0] not in ("NOTICE", MARKER)]


@pytest.fixture
def repo(upstreams: Path, run: RunCli) -> Path:
    """acme/skills (MIT), brought in, with remix `myx` of `x`, whose run.sh can run."""
    made = make_repo(
        upstreams,
        "acme/skills",
        {
            "LICENSE": MIT,
            "skills/x/SKILL.md": SKILL_X,
            "skills/x/scripts/run.sh": run_sh(upstreams),
            "skills/x/notes.txt": "plain\n",
        },
        executable={"skills/x/scripts/run.sh"},
    )
    ok(run, "add", "acme/skills")
    ok(run, "remix", "x", "--as", "myx")
    return made


@pytest.fixture
def remix(home: Path, repo: Path) -> Path:
    return home / "remixes" / "myx"


@pytest.fixture
def personal(user_home: Path) -> Path:
    return user_home / ".claude" / "skills"


def expected_notice(repo: Path) -> str:
    version = git(repo, "rev-parse", "HEAD")
    lines = [
        *HEADER,
        f"- acme/skills: https://github.com/acme/skills (MIT), from version {version[:12]}",
        "  Copyright (c) 2026 Skill Makers",
        "",
        "The MIT License that those marked MIT carry, under their copyright lines above:",
        "",
    ]
    return "\n".join(lines) + "\n" + notice.MIT_PERMISSION + "\n"


def installs_recorded(home: Path) -> list[dict]:
    return Manifest.load(home / "pile.toml").items(installs.TABLE)


def test_install_into_claude_code(  # AC-27
    run: RunCli, repo: Path, remix: Path, personal: Path, home: Path, upstreams: Path
) -> None:
    out = ok(run, "install", "myx", "--tool", "claude-code")
    dest = personal / "myx"
    assert out == f"Installed remix 'myx' into Claude Code, personal, at {dest}\n"
    assert without_install_files(dest) == everything(remix)
    assert ("scripts/run.sh", run_sh(upstreams).encode(), True) in everything(dest)  # as is
    assert not (upstreams.parent / "ran").exists()  # and never run (Q4)
    assert stat.S_IMODE(dest.stat().st_mode) == 0o755  # read like any skill folder
    assert (dest / "NOTICE").read_text() == expected_notice(repo)
    marker = json.loads((dest / MARKER).read_text())
    origin = Manifest.load(home / "pile.toml").items("snapshot")[0]["id"]
    assert marker == {
        "remix": "myx",
        "skill": "x",
        "from": origin,
        "installed": snapshot_id(dest, frozenset({MARKER})),
    }
    assert installs_recorded(home) == [
        {"remix": "myx", "tool": "claude-code", "place": "personal", "path": str(dest)}
    ]


def test_install_into_a_project(  # AC-28
    run: RunCli, remix: Path, tmp_path: Path, home: Path, personal: Path
) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    out = ok(run, "install", "myx", "--tool", "claude-code", "--project", str(project))
    dest = project / ".claude" / "skills" / "myx"
    assert out == f"Installed remix 'myx' into Claude Code, project {project}, at {dest}\n"
    assert without_install_files(dest) == everything(remix)
    assert not personal.exists()
    ok(run, "install", "myx", "--tool", "claude-code")
    assert installs_recorded(home) == [
        {
            "remix": "myx",
            "tool": "claude-code",
            "place": "project",
            "path": str(dest),
            "project": str(project),
        },
        {"remix": "myx", "tool": "claude-code", "place": "personal", "path": str(personal / "myx")},
    ]


def test_a_project_that_is_not_a_folder_is_refused(
    run: RunCli, remix: Path, tmp_path: Path
) -> None:
    result = run("install", "myx", "--tool", "claude-code", "--project", str(tmp_path / "nope"))
    assert (result.code, result.err) == (REFUSED, f"No project folder at {tmp_path / 'nope'}.\n")


def test_reinstall_after_edits_matches_the_remix_and_touches_nothing_else(  # AC-29
    run: RunCli, remix: Path, personal: Path, user_home: Path, home: Path
) -> None:
    make_skill(personal, "other", "# Steps\nTheirs.\n")
    ok(run, "install", "myx", "--tool", "claude-code")
    skill_md = remix / "SKILL.md"
    skill_md.write_text(skill_md.read_text().replace("Do it.", "Do it my way."))
    (remix / "notes.txt").unlink()
    outside = [e for e in everything(user_home) if not e[0].startswith(".claude/skills/myx")]
    ok(run, "install", "myx", "--tool", "claude-code")
    dest = personal / "myx"
    assert without_install_files(dest) == everything(remix)
    assert not (dest / "notes.txt").exists()
    assert [e for e in everything(user_home) if not e[0].startswith(".claude/skills/myx")] == (
        outside
    )
    assert len(installs_recorded(home)) == 1


def test_a_folder_compostskills_did_not_make_is_not_overwritten(  # AC-30
    run: RunCli, remix: Path, personal: Path, home: Path
) -> None:
    theirs = make_skill(personal, "myx", "# Steps\nTheirs.\n")
    before = everything(theirs)
    result = run("install", "myx", "--tool", "claude-code")
    assert result.code == REFUSED
    assert result.err == (
        f"{theirs} holds a skill compostskills didn't install. Nothing was changed. To replace "
        "it on purpose, run the same command with --replace: compostskills keeps a snapshot of "
        "the folder first, so it can be restored.\n"
    )
    assert everything(theirs) == before
    assert installs_recorded(home) == []


def test_replace_keeps_the_old_folder_as_a_snapshot_then_installs(  # AC-30, --replace
    run: RunCli, remix: Path, personal: Path, home: Path
) -> None:
    theirs = make_skill(personal, "myx", "# Steps\nTheirs.\n")
    before, sid = everything(theirs), snapshot_id(theirs)
    out = ok(run, "install", "myx", "--tool", "claude-code", "--replace")
    kept = home / "snapshots" / sid.removeprefix("sha256:")
    assert out.splitlines() == [
        f"The folder that was at {theirs} is kept as snapshot {sid} "
        f"(source 'replaced:claude-code:personal:myx'). Its files are at {kept}.",
        f"Installed remix 'myx' into Claude Code, personal, at {theirs}",
    ]
    assert everything(kept) == before
    assert without_install_files(theirs) == everything(remix)
    m = Manifest.load(home / "pile.toml")
    assert m.items("source")[-1]["name"] == "replaced:claude-code:personal:myx"
    assert m.items("snapshot")[-1] == {
        "id": sid,
        "source": "replaced:claude-code:personal:myx",
        "skill": "replaced:claude-code:personal:myx",
        "path": ".",
    }


def corrupt_marker(dest: Path) -> None:
    (dest / MARKER).write_text("not json")


@pytest.mark.parametrize(
    "change",
    [
        pytest.param(lambda d: (d / "SKILL.md").write_text("mine now\n"), id="a-file-edited"),
        pytest.param(lambda d: (d / "extra.md").write_text("new\n"), id="a-file-added"),
        pytest.param(lambda d: (d / "notes.txt").unlink(), id="a-file-deleted"),
        pytest.param(lambda d: (d / "NOTICE").write_text("mine\n"), id="the-notice-edited"),
        pytest.param(corrupt_marker, id="marker-not-json"),
        pytest.param(lambda d: (d / MARKER).write_text("[]"), id="marker-not-an-object"),
        pytest.param(lambda d: (d / "link").symlink_to("/etc/hosts"), id="a-link-out-added"),
    ],
)
def test_an_installed_copy_changed_since_is_not_overwritten(
    run: RunCli, remix: Path, personal: Path, change
) -> None:
    ok(run, "install", "myx", "--tool", "claude-code")
    dest = personal / "myx"
    change(dest)
    before = everything(dest)
    result = run("install", "myx", "--tool", "claude-code")
    assert result.code == REFUSED
    assert result.err.startswith(f"{dest} was changed after compostskills installed it. ")
    assert "--replace" in result.err
    assert everything(dest) == before


def test_an_install_whose_marker_became_a_link_is_not_taken_as_ours(
    run: RunCli, remix: Path, personal: Path, tmp_path: Path
) -> None:
    ok(run, "install", "myx", "--tool", "claude-code")
    dest = personal / "myx"
    elsewhere = tmp_path / "marker.json"
    (dest / MARKER).rename(elsewhere)
    (dest / MARKER).symlink_to(elsewhere)
    result = run("install", "myx", "--tool", "claude-code")
    assert result.code == REFUSED
    assert result.err.startswith(f"{dest} holds a skill compostskills didn't install. ")


def test_replace_over_a_changed_install_keeps_it_under_a_new_source_name(
    run: RunCli, remix: Path, personal: Path, home: Path
) -> None:
    make_skill(personal, "myx", "# Steps\nTheirs.\n")
    ok(run, "install", "myx", "--tool", "claude-code", "--replace")
    dest = personal / "myx"
    (dest / "SKILL.md").write_text("mine now\n")
    sid = snapshot_id(dest)
    out = ok(run, "install", "myx", "--tool", "claude-code", "--replace")
    assert "(source 'replaced:claude-code:personal:myx:2')" in out
    assert (Store(home).get(sid) / "SKILL.md").read_text() == "mine now\n"
    assert without_install_files(dest) == everything(remix)


def test_an_unchanged_install_reinstalls_without_keeping_a_snapshot(
    run: RunCli, remix: Path, home: Path
) -> None:
    ok(run, "install", "myx", "--tool", "claude-code")
    out = ok(run, "install", "myx", "--tool", "claude-code", "--replace")
    assert "kept" not in out
    assert [s["name"] for s in Manifest.load(home / "pile.toml").items("source")] == ["acme/skills"]


def test_an_unknown_tool_is_refused_with_the_tools_supported(  # AC-31
    run: RunCli, remix: Path, user_home: Path, home: Path
) -> None:
    before = everything(user_home)
    result = run("install", "myx", "--tool", "notatool")
    assert (result.code, result.err) == (
        REFUSED,
        "Unknown tool 'notatool'. Supported tools: claude-code.\n",
    )
    assert everything(user_home) == before
    assert installs_recorded(home) == []


def test_a_copied_home_installs_the_same_on_another_computer(  # AC-32
    run: RunCli, run_cli: RunCli, remix: Path, personal: Path, home: Path, tmp_path: Path
) -> None:
    ok(run, "install", "myx", "--tool", "claude-code")
    first = everything(personal / "myx")
    copy = tmp_path / "synced" / "cs-home"
    shutil.copytree(home, copy, symlinks=True)
    shutil.rmtree(home)  # nothing of the first computer is left to reach back into
    shutil.rmtree(personal)
    second = tmp_path / "second"
    second.mkdir()
    env = {"HOME": str(second), "COMPOSTSKILLS_HOME": str(copy)}
    result = run_cli("install", "myx", "--tool", "claude-code", env=env)
    assert result.code == OK, result.err
    there = second / ".claude" / "skills" / "myx"
    assert everything(there) == first


def test_an_unknown_remix_is_refused(run: RunCli, remix: Path) -> None:
    result = run("install", "nope", "--tool", "claude-code")
    assert (result.code, result.err) == (REFUSED, "No remix named 'nope'.\n")


def gone(remix: Path) -> None:
    shutil.rmtree(remix)


def linked(remix: Path) -> None:
    moved = remix.with_name("elsewhere")
    remix.rename(moved)
    remix.symlink_to(moved)


def link_out(remix: Path) -> None:
    (remix / "out").symlink_to("/etc/hosts")


def notice_folder(remix: Path) -> None:
    (remix / "NOTICE").mkdir()
    (remix / "NOTICE" / "a").write_text("a\n")


def own_marker(remix: Path) -> None:
    (remix / MARKER).write_text("{}")


@pytest.mark.parametrize(
    ("spoil", "message"),
    [
        pytest.param(gone, "The folder of remix 'myx' is missing: nothing is at {r}.", id="gone"),
        pytest.param(
            linked, "The folder of remix 'myx' is missing: nothing is at {r}.", id="a-link"
        ),
        pytest.param(
            link_out,
            "Can't install remix 'myx': out points outside the skill folder. "
            "Nothing was installed.",
            id="holds-a-link-out",
        ),
        pytest.param(
            own_marker,
            "Can't install remix 'myx': it holds .compostskills.json, which an install writes "
            "for itself. Rename or remove that file. Nothing was installed.",
            id="holds-the-marker",
        ),
        pytest.param(
            notice_folder,
            "Can't install remix 'myx': it holds a folder named NOTICE, where an install writes "
            "the NOTICE file. Rename that folder. Nothing was installed.",
            id="holds-a-notice-folder",
        ),
    ],
)
def test_a_remix_that_cannot_be_installed_is_refused(
    run: RunCli, remix: Path, personal: Path, spoil, message: str
) -> None:
    spoil(remix)
    result = run("install", "myx", "--tool", "claude-code")
    assert (result.code, result.err) == (REFUSED, message.format(r=remix) + "\n")
    assert not personal.exists()


def test_a_remix_folder_that_cannot_be_read_is_refused(
    run: RunCli, remix: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unreadable(folder: Path) -> None:
        raise UnsafePath(".", "could not be read")

    monkeypatch.setattr(installs, "check_tree", unreadable)
    result = run("install", "myx", "--tool", "claude-code")
    assert result.err == (
        "Can't install remix 'myx': its folder could not be read. Nothing was installed.\n"
    )


@pytest.mark.parametrize("replace", [[], ["--replace"]], ids=["plain", "with-replace"])
@pytest.mark.parametrize(
    ("make", "what"),
    [
        pytest.param(lambda d: d.symlink_to(d.parent / "real"), "a link", id="a-link"),
        pytest.param(lambda d: d.write_text("a file\n"), "not a folder", id="a-file"),
    ],
)
def test_a_link_or_file_where_the_skill_goes_is_never_replaced(
    run: RunCli, remix: Path, personal: Path, make, what: str, replace: list[str]
) -> None:
    personal.mkdir(parents=True)
    (personal / "real").mkdir()
    dest = personal / "myx"
    make(dest)
    before = everything(personal)
    result = run("install", "myx", "--tool", "claude-code", *replace)
    assert (result.code, result.err) == (
        REFUSED,
        f"{dest} is {what}, so compostskills won't install over it, even with --replace. "
        "Nothing was changed. Move it away yourself to install here.\n",
    )
    assert everything(personal) == before


def add_git_folder(folder: Path) -> None:
    (folder / ".git").mkdir()
    (folder / ".git" / "HEAD").write_text("ref: refs/heads/main\n")


def add_git_file(folder: Path) -> None:
    (folder / "sub").mkdir()
    (folder / "sub" / ".git").write_text("gitdir: elsewhere\n")


@pytest.mark.parametrize("replace", [[], ["--replace"]], ids=["plain", "with-replace"])
@pytest.mark.parametrize("add_git", [add_git_folder, add_git_file], ids=["a-folder", "a-file"])
@pytest.mark.parametrize("ours", [False, True], ids=["theirs", "installed-before"])
def test_a_folder_holding_a_git_is_never_replaced_and_no_replace_is_offered(
    run: RunCli, remix: Path, personal: Path, home: Path, replace: list[str], add_git, ours: bool
) -> None:
    if ours:
        ok(run, "install", "myx", "--tool", "claude-code")
        theirs = personal / "myx"
    else:
        theirs = make_skill(personal, "myx", "# Steps\nTheirs.\n")
    add_git(theirs)
    before = everything(theirs)
    result = run("install", "myx", "--tool", "claude-code", *replace)
    assert (result.code, result.err) == (
        REFUSED,
        f"{theirs} holds a .git, which a snapshot can't keep, so it can't be replaced safely. "
        "Nothing was changed. Move the folder away yourself to install here.\n",
    )
    assert everything(theirs) == before
    assert len(Manifest.load(home / "pile.toml").items("source")) == 1


@pytest.mark.parametrize(
    ("unsafe", "what"),
    [
        pytest.param(
            UnsafePath("out", "points outside the skill folder"),
            "out points outside the skill folder",
            id="a-file",
        ),
        pytest.param(
            UnsafePath(".", "could not be read"), "the folder could not be read", id="the-folder"
        ),
    ],
)
def test_replace_refuses_a_folder_it_cannot_keep(
    run: RunCli,
    remix: Path,
    personal: Path,
    home: Path,
    monkeypatch: pytest.MonkeyPatch,
    unsafe: UnsafePath,
    what: str,
) -> None:
    theirs = make_skill(personal, "myx", "# Steps\nTheirs.\n")
    before = everything(theirs)

    def refuse(self: Store, folder: Path, skill: str | None = None) -> None:
        raise unsafe

    monkeypatch.setattr(Store, "keep", refuse)
    result = run("install", "myx", "--tool", "claude-code", "--replace")
    assert (result.code, result.err) == (
        REFUSED,
        f"{theirs} can't be kept as a snapshot, so it can't be replaced safely: {what}. "
        "Nothing was changed.\n",
    )
    assert everything(theirs) == before


def test_replace_with_a_real_link_out_is_refused(run: RunCli, remix: Path, personal: Path) -> None:
    theirs = make_skill(personal, "myx", "# Steps\nTheirs.\n")
    (theirs / "out").symlink_to("/etc/hosts")
    result = run("install", "myx", "--tool", "claude-code", "--replace")
    assert result.err == (
        f"{theirs} can't be kept as a snapshot, so it can't be replaced safely: out points "
        "outside the skill folder. Nothing was changed.\n"
    )


@pytest.mark.parametrize("already_stored", [False, True], ids=["new-snapshot", "stored-before"])
def test_a_failed_save_while_keeping_leaves_the_folder_and_no_new_snapshot(
    run: RunCli,
    repo: Path,
    remix: Path,
    personal: Path,
    home: Path,
    monkeypatch: pytest.MonkeyPatch,
    already_stored: bool,
) -> None:
    dest = personal / "myx"
    if already_stored:  # the same files as x's snapshot, which the store holds already
        shutil.copytree(Store(home).get(snapshot_id(remix)), dest)
    else:
        make_skill(personal, "myx", "# Steps\nTheirs.\n")
    before, sid = everything(dest), snapshot_id(dest)

    def refuse(self: Manifest) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(Manifest, "save", refuse)
    result = run("install", "myx", "--tool", "claude-code", "--replace")
    assert (result.code, result.err) == (REFUSED, "compostskills stopped: disk full.\n")
    assert everything(dest) == before
    assert (home / "snapshots" / sid.removeprefix("sha256:")).exists() == already_stored


@pytest.mark.parametrize("installed_before", [False, True], ids=["fresh", "reinstall"])
def test_a_failed_copy_leaves_the_folder_as_it_was(
    run: RunCli,
    remix: Path,
    personal: Path,
    monkeypatch: pytest.MonkeyPatch,
    installed_before: bool,
) -> None:
    if installed_before:
        ok(run, "install", "myx", "--tool", "claude-code")
    (remix / "notes.txt").write_text("changed\n")

    def files_there() -> list[tuple[str, bytes | None, bool]]:
        return everything(personal) if personal.exists() else []

    before = files_there()

    def fail(*args: object, **kwargs: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(shutil, "copymode", fail)
    result = run("install", "myx", "--tool", "claude-code")
    assert (result.code, result.err) == (REFUSED, "compostskills stopped: disk full.\n")
    assert files_there() == before


def test_installing_into_a_folder_that_cant_be_written_says_which(
    run: RunCli, remix: Path, personal: Path, monkeypatch: pytest.MonkeyPatch
) -> None:  # OLI-516 AC-2
    personal.mkdir(parents=True)
    made = tempfile.mkdtemp

    def mkdtemp(prefix: str, dir: Path) -> str:
        if Path(dir) == personal:  # the tool's skills folder, as the computer refuses it
            raise PermissionError(13, "Permission denied", str(Path(dir) / f"{prefix}x1y2"))
        return made(prefix=prefix, dir=dir)

    monkeypatch.setattr(tempfile, "mkdtemp", mkdtemp)

    result = run("install", "myx", "--tool", "claude-code")

    assert (result.code, result.err) == (
        REFUSED,
        f"Can't use {personal}: permission denied. Check that you can read and write there, "
        "then try again.\n",
    )
    assert list(personal.iterdir()) == []


@pytest.mark.parametrize("installed_before", [False, True], ids=["fresh", "reinstall"])
def test_a_failed_swap_puts_the_old_install_back(
    run: RunCli,
    remix: Path,
    personal: Path,
    monkeypatch: pytest.MonkeyPatch,
    installed_before: bool,
) -> None:
    if installed_before:
        ok(run, "install", "myx", "--tool", "claude-code")
    else:
        personal.mkdir(parents=True)
    (remix / "notes.txt").write_text("changed\n")
    before = everything(personal)
    rename = Path.rename

    def fail_incoming(self: Path, target: str | os.PathLike[str]) -> Path:
        if self.name.startswith(".incoming-"):
            raise OSError("cross-device link")
        return rename(self, target)

    monkeypatch.setattr(Path, "rename", fail_incoming)
    result = run("install", "myx", "--tool", "claude-code")
    assert (result.code, result.err) == (REFUSED, "compostskills stopped: cross-device link.\n")
    assert everything(personal) == before


def test_a_skills_own_notice_is_kept_after_the_sources(
    run: RunCli, repo: Path, remix: Path, personal: Path
) -> None:
    (remix / "NOTICE").write_text("Apache notice of the skill.\n")
    (remix / "NOTICE").chmod(0o755)
    ok(run, "install", "myx", "--tool", "claude-code")
    installed = personal / "myx" / "NOTICE"
    assert installed.read_text() == (
        expected_notice(repo) + "\nThe skill's own NOTICE follows.\n\nApache notice of the skill.\n"
    )
    assert not installed.stat().st_mode & stat.S_IXUSR


def test_the_notice_names_every_source_a_remix_came_from(
    run: RunCli, tmp_path: Path, personal: Path
) -> None:
    make_skill(tmp_path / "pack", "y", "# Steps\nSame.\n")
    make_skill(tmp_path / "copy", "y", "# Steps\nSame.\n")
    ok(run, "add", "--path", str(tmp_path / "pack"))
    ok(run, "add", "--path", str(tmp_path / "copy"))
    ok(run, "remix", "y", "--as", "myy")
    ok(run, "install", "myy", "--tool", "claude-code")
    assert (personal / "myy" / "NOTICE").read_text() == "\n".join(
        [
            *HEADER,
            "- copy: a local folder (unknown)",
            "  No copyright line was found.",
            "- pack: a local folder (unknown)",
            "  No copyright line was found.",
        ]
    ) + "\n"


def test_render_names_a_repo_with_no_version_recorded() -> None:
    source = Source("s", "github", "o/r", None, "Apache-2.0", "Copyright 2026 O")
    assert notice.render([source]).splitlines()[3:] == [
        "- s: https://github.com/o/r (Apache-2.0)",
        "  Copyright 2026 O",
    ]


@pytest.mark.parametrize(
    ("license", "carries_mit"),
    [
        pytest.param("MIT and Apache-2.0", True, id="mit-among-several"),
        pytest.param("Apache-2.0 and MIT", True, id="mit-named-last"),
        pytest.param("MIT-0", False, id="a-name-that-only-starts-with-mit"),
        pytest.param("MIT (by name only)", True, id="mit-by-name-only"),  # OLI-516 AC-9
    ],
)
def test_the_mit_text_comes_with_any_source_that_carries_mit(
    license: str, carries_mit: bool
) -> None:
    source = Source("s", "github", "o/r", None, license, "Copyright 2026 O")
    assert (notice.MIT_PERMISSION in notice.render([source])) is carries_mit


def test_an_old_install_that_cannot_be_cleared_away_still_leaves_the_new_one_recorded(
    run: RunCli, remix: Path, personal: Path, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ok(run, "install", "myx", "--tool", "claude-code")
    (remix / "notes.txt").write_text("changed\n")
    rmtree = shutil.rmtree

    def stuck(path: Path, ignore_errors: bool = False, **kwargs: object) -> None:
        if Path(path).name.startswith(".outgoing-") and not ignore_errors:
            raise PermissionError("read-only")

    monkeypatch.setattr(shutil, "rmtree", stuck)
    ok(run, "install", "myx", "--tool", "claude-code")
    monkeypatch.setattr(shutil, "rmtree", rmtree)
    assert without_install_files(personal / "myx") == everything(remix)
    assert len(installs_recorded(home)) == 1


def test_a_replaced_folder_never_stands_in_for_a_skill_of_the_same_name(
    run: RunCli, repo: Path, personal: Path, home: Path
) -> None:
    ok(run, "remix", "x", "--as", "x")
    store = Store(home)
    upstream_x = Manifest.load(home / "pile.toml").items("snapshot")[0]["id"]
    shutil.copytree(store.get(upstream_x), personal / "x")  # the same files, so the same id
    ok(run, "install", "x", "--tool", "claude-code", "--replace")
    ok(run, "install", "x", "--tool", "claude-code")
    assert "replaced:" not in (personal / "x" / "NOTICE").read_text()
    ok(run, "remix", "x", "--as", "x2")
    assert ok(run, "lineage", "x2").startswith("x2, a remix of x from acme/skills:")
