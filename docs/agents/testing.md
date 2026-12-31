# Tests and gates

## Test convention

pytest with uv (Python 3.12+), as approved on OLI-434 (Q1). The dev group is the default, so a
plain `uv run` has pytest, hypothesis, ruff and pyright.

- Tests live in `tests/`, shared fixtures in `tests/conftest.py`: `run_cli` calls `cli.main`
  in-process with a temporary `HOME` and captured output; `user_home` is that home;
  `make_skill` writes a skill folder. For commands that read upstreams, `upstreams` is a folder
  of local repos, `home` is `COMPOSTSKILLS_HOME`, and `run` calls `cli.main` with both set.
- Every `run_cli` call and every `Refusal` built in the suite fails the test if its text holds a
  git word, a git ref or a full-length version (`git_words` in `tests/test_plain_words.py`,
  AC-33), so a new command's tests check its wording with no extra step. `scan --json` and
  `status --json` output, file paths and the quoted field `'pin'` are left out; `sha256:` snapshot ids and quoted
  echoes of input may be full length. Pick test inputs (skill names, headings) that aren't git
  words, and build a `Refusal` only where it is raised.
- Sample skills, plugins and upstream repos used as input live in `tests/fixtures/`.
  `tests/fixtures/repos.py` builds local git repos (`make_repo`, `commit`, each taking `when` to
  date a version) that answer at `file://<root>/owner/repo.git`; point
  `COMPOSTSKILLS_GITHUB_BASE` at `file://<root>`, with `FILE_UPSTREAMS` from `tests/conftest.py`
  in the environment so git reads a file address on every git version (the `run` fixture sets both).
  `tests/fixtures/acme.py` holds the acme/skills repo that status and rulings tests share
  (`acme`, the skill texts, `moved` for a new upstream version, `status` to run it).
- `tests/fixtures/compost/` holds compost's own `pile.toml`, `pile.py` (with `claude_config.py`,
  which it imports) and MIT LICENSE, copied unedited from the compost version in its `VERSION`.
  `tests/fixtures/compost_reference.py` names the folder and version, and its `load_pile_py()`
  imports that `pile.py` unedited, for tests that check compostskills against it; the
  `compost_pile_toml` (a temporary copy) and `compost_pile_py` fixtures hand the files to tests. ruff and pyright skip
  the folder. To move to a newer compost, copy the files again and update `VERSION`.
- `tests/fixtures/licenses/` holds the GPL-3, LGPL-2.1 and Apache-2.0 texts, copied verbatim
  (as they allow), so license detection is tested against the real wording.
- Delete `__pycache__` before trusting a run after a same-length edit made within one second:
  Python's bytecode check is mtime plus size, and a stale `.pyc` will run the old line.
- The fit tests run real sandboxed checks, so on Linux they need `bwrap` (`apt-get install
  bubblewrap`; CI runs `scripts/ci-sandbox`). On a Mac they use its own sandbox, and the tests for
  a missing `bwrap` are skipped, so read coverage from Linux.
- Each acceptance criterion AC-N maps to a test node id or parametrize id, recorded in the
  issue's AC table.
- Tests touch no network and no real home directory: upstream repos are local fixture git repos,
  and the scan runs against a temporary home. The one exception is marked `integration` and left
  out of a plain `uv run pytest`: `tests/test_pile_parity.py` mirrors compost's nine real input
  upstreams and three reference ones from GitHub and checks `compostskills --manifest <pile.toml> status --paths --references` against `pile.py` on
  them (AC-13). It pins each source to a fixed past version and compares up to a fixed later one,
  both in `tests/fixtures/compost/versions.toml`, so the answer doesn't move with upstream. The
  comparison itself reads only the local mirrors, with this computer's git settings kept out. The
  mirrors are whole bare clones: a blobless mirror can't serve the blobless clone `pile.py` makes.
- The garden's page is tested in a real browser, in `tests/test_garden_page.py`, with Playwright and
  the Chrome on this computer (`COMPOSTSKILLS_TEST_CHROME` names another). Those tests are marked
  `browser` and left out of a plain `uv run pytest`, so its script isn't counted in the coverage: a
  change to a script or the style in `garden/` or a plant's size needs that run.
  `tests/test_garden.py` reads the same page with a parser (`tests/garden.py`), which tells a leaf
  from a fruit by what is drawn.
- BDD feature files: no.

## Gates

`compost:verify` runs these in order and stops at the first failure. CI
(`.github/workflows/ci.yml`) runs the same list, then the smoke command.

| Gate | Command |
|---|---|
| Tests and coverage | `uv run pytest` (coverage options and `fail_under = 100` are in `pyproject.toml`) |
| The garden's page in Chrome | `uv run pytest -m browser --no-cov` |
| Lint | `uv run ruff check .` |
| Format | `uv run ruff format --check .` |
| Types | `uv run pyright` |
| Parity with compost (network) | `uv run pytest -m integration --no-cov` |

## Run

Smoke command: `scripts/smoke`. It runs `compostskills scan` against a throwaway home holding one
skill, then `compostskills add --path` on that skills folder, then `compostskills add acme/skills` against a
local repo standing in for GitHub, then `compostskills remix` and `compostskills lineage` on the
local skill, then `compostskills garden` on that remix and `compostskills garden` for all of them, then `compostskills add --path --from` on an edited copy of the repo's skill, then `compostskills status` after a change upstream, then `compostskills rule` on its card, refused over an edit and then with `--replace`, and `compostskills advance`, then `compostskills install` of the remix into Claude Code, then `compostskills status --paths`, `diff` and `notice` on a compost-style `pile.toml`, then `add --path --from` on two copies of the skill's first version (one joining the recorded source, one with `--at`) and a `status` that shows a card for each, and exits non-zero when a skill isn't listed, no snapshot is kept, lineage doesn't
show an unchanged and an added section, garden doesn't count them or draw the added one, its page doesn't hold it, status shows no card for the changed section, rule replaces an edit without `--replace` or keeps no snapshot with it, rule doesn't adopt it or advance doesn't leave the source up to date, the local source isn't shown as having no upstream to watch, the installed remix or its NOTICE is missing, `status --paths` doesn't map the change to its target, `diff` doesn't show it, or `notice` doesn't credit the source. It ends with `compostskills fit --yes` on a project of its own holding one task, run through the fake `claude` in `tests/fixtures/fit/fake_claude`, and exits non-zero when the preview doesn't show the remix's arm and its runs, or the report doesn't give upstream its verdict or weigh the remix against upstream, or `lineage` doesn't end with the last fit test. Later slices extend it as commands land.

| Feature | How to reach it | Expected result |
|---|---|---|
| help | `uv run compostskills`, or with `--help` | the same help page either way, ending with the command to start with; nothing on stderr, exit 0 |
| scan | `HOME=<tmp> uv run compostskills scan` | each skill listed with its place and origin |
| add | `COMPOSTSKILLS_HOME=<tmp> uv run compostskills add --path <folder>` | each skill listed with its snapshot id; `pile.toml` records the source |
| add from GitHub | `COMPOSTSKILLS_HOME=<tmp> COMPOSTSKILLS_GITHUB_BASE=file://<folder of owner/repo.git> uv run compostskills add owner/repo` | each skill listed; the source records its version and license |
| add --from | `COMPOSTSKILLS_HOME=<tmp> COMPOSTSKILLS_GITHUB_BASE=file://<folder of owner/repo.git> uv run compostskills add --path <edited copy> --from owner/repo/<path to skill>`, then `uv run compostskills lineage <folder name>` | the upstream skill listed with its snapshot id; a remix named for the folder, matching sections unchanged, the rest edited or yours |
| add --from --at | the same with `--at <version, 12 characters or more>` or `--at <YYYY-MM-DD>`, on a copy of an earlier version, then `uv run compostskills status` | "Added '<source>' from owner/repo at version <that version>" (with "the newest on or before <day>" for a day); status shows a card for each section upstream changed since |
| add --from, joining | a second `add --path <copy> --from owner/repo/<another skill>` with the same source name | "Joined '<source>', which is at version <v>:"; one source for the repo, the new skill's snapshot at that version; `advance` asks for a new `status` first |
| status | `COMPOSTSKILLS_HOME=<tmp> COMPOSTSKILLS_GITHUB_BASE=file://<folder of owner/repo.git> uv run compostskills status`, after a new version upstream | one update card per section a remix took that changed or was removed, and per section added upstream, edited or not and any code named; a ruled card shows its ruling; other changes inside a skill a remix came from (a part no remix took, whether SKILL.md can run) as one-line notes, naming code; changes elsewhere counted in one line, "N changed files feed nothing of yours"; a local source as "no upstream to watch"; a source it can't check as one line on stderr, with exit 2 |
| status --all | the same with `--all` | the same cards, then every changed file that feeds nothing, under "Changes that feed nothing of yours" |
| status --json | the same with `--json` | one JSON document on stdout: each source's state, versions, cards (remix, section, kind, `edited_in_remix`, code files, diff, ruling), notes and `feeds_nothing`; problems on stderr with the same exit codes |
| lineage --json | `COMPOSTSKILLS_HOME=<tmp> uv run compostskills lineage <remix> --json` | one JSON document: remix, skill, source, each section's status and origin, and the last fit test or null |
| color | `FORCE_COLOR=1 ... uv run compostskills status` (or a real terminal) | card headers, "You have edited" lines and diffs in color; none with `NO_COLOR`, in a pipe, or with `--json` |
| a closed pipe | `(HOME=<tmp> uv run compostskills scan; echo $? >&2) \| true` | nothing but the exit code, 141 (0 when the output was written before the reader went) |
| status --paths | `COMPOSTSKILLS_GITHUB_BASE=file://<folder of owner/repo.git> uv run compostskills --manifest <compost pile.toml> status --paths` | for each compost source with role `input`: the files changed since its pin, under each target they feed, then "Feeds nothing in compost:"; the same changes as `pile.py status`, with targets in name order and every unmapped file listed |
| status --paths --references | `... uv run compostskills --manifest <compost pile.toml> status --paths --references` | the same, with each `reference` source after it in manifest order, labelled `(owner/repo, reference)`, its changes under "Feeds nothing in compost:" |
| diff | `... uv run compostskills --manifest <compost pile.toml> diff <source> <path> [--to <version>]` | a unified diff of that one file from the source's version to the newest (or `--to`), headed `<path> at version <v>`; one line instead when it is unchanged, not text, new or gone and empty, or changed only in its line endings |
| advance --to | `... uv run compostskills --manifest <compost pile.toml> advance <source> --to <version>` | the source's `pin` line rewritten to the full version, the rest of the file byte for byte as it was (as `pile.py advance` writes it), and "<source> is now at version <new> (was <old>)."; a version given as 12 characters or in full, a tag followed to what it tags |
| notice | `uv run compostskills --manifest <compost pile.toml> notice [--check]` | NOTICE beside the manifest, byte for byte as `pile.py notice` writes it; `--check` writes nothing and exits 1 when it is missing or out of date |
| rule | `COMPOSTSKILLS_HOME=<tmp> ... uv run compostskills rule <remix> <section> adopt --note why`, after status shows a card | "Ruled adopt on <remix>, <section>: <kind>." and what it did; the remix holds upstream's section; how many cards are left, or the advance command when none are |
| rule, on text of the person's own | the same, after editing that section in the remix; then again with `--replace` | first: "Refused: remix '<remix>' has your own version of <section>" and the lines that would go on stderr, exit 1, nothing changed; with `--replace`: the ruling, and "Your remix as it was before is kept as a snapshot at <folder>." |
| advance | `COMPOSTSKILLS_HOME=<tmp> ... uv run compostskills advance <source>` | with cards unruled: the waiting cards on stderr, exit 1, nothing changed; with all ruled: "<source> is now at version <v>." and the next status shows it up to date |
| install | `HOME=<tmp> COMPOSTSKILLS_HOME=<tmp> uv run compostskills install <remix> --tool claude-code [--project <folder>] [--replace]` | the remix's files in `<home or project>/.claude/skills/<remix>` with a NOTICE naming each source and its license and a `.compostskills.json` marker; a folder compostskills didn't install, or one changed since, refused unless `--replace`, which keeps it as a snapshot first |
| remix and lineage | `COMPOSTSKILLS_HOME=<tmp> uv run compostskills remix <skill> --as <name>`, edit `<tmp>/remixes/<name>/SKILL.md`, then `uv run compostskills lineage <name>` | each section listed as unchanged, edited, yours, removed from your remix, or no longer in your remix |
| garden | `COMPOSTSKILLS_HOME=<tmp> uv run compostskills garden` | the path of `<tmp>/garden/garden.html`, then how many plants there are and how many hold words of the person's; a remix that can't be read is named on stderr, with exit 2. Open it at phone and desktop widths after changing `garden/`: the tests check where things are, not whether they are good to look at |
| garden, one plant | `COMPOSTSKILLS_HOME=<tmp> uv run compostskills garden <remix>` | the path of `<tmp>/garden/<remix>.svg`, then how many sections and files came with the skill, were edited, are the person's or are left out; the picture opens in a browser with a mark for each part and a key to them |
| garden --mine | `COMPOSTSKILLS_HOME=<tmp> uv run compostskills garden --mine <remix>` | "<remix> is marked as yours."; every part of its plant is a fruit from then on, and `--not-mine` undoes it |
| update | from a copy installed with `uv tool install` or `pipx install` (set `UV_TOOL_DIR` and `UV_TOOL_BIN_DIR`, or `PIPX_HOME` and `PIPX_BIN_DIR`, to try one apart from your own): `compostskills update` | "Updated compostskills from <old> to <new>." and where to read what changed, or that it is the newest already. From `uv run` it refuses: that copy wasn't installed by either |
| fit | `COMPOSTSKILLS_HOME=<tmp> uv run compostskills fit <remix> --project <folder with .compostskills/tasks.toml>` | the preview (arms, tasks kept and left out, code in the skill, run count, ceiling), a question (`--yes` skips it), then one progress line per run on stderr and the fit report: passes per task, cost and time per arm, each verdict against no skill, the remix against upstream, with `--sections` each section taken out against the whole skill, the skill files the agent opened, and where the full report is kept (`fits/` under the compostskills folder; `lineage <remix>` then ends with the last fit test). A real run spends money: point `PATH` at `tests/fixtures/fit/fake_claude` (with `FAKE_FIT_PLAN` and `FAKE_FIT_LOG`) to drive it for free |

## Fuzzing

`scripts/fuzz` makes up histories (upstream changes, a person's edits, rulings, installs, a full
disk or a kill part way, a second command in the middle of the first), plays each through the real
CLI in a temporary home, and after every command checks what compostskills promises. Above all: no
text of the person's is lost without a word. The promises are the `Broken(...)` lines in
`tests/fuzz/play.py`, and a history is plain data, so a failing one pastes into an issue.

- `scripts/fuzz --minutes 10` plays for ten minutes on every core. Exit 0: nothing new. Exit 1:
  something to file, written ready for an issue in `report.md`. Exit 2: the fuzzer failed, or did
  too little to say, so the run says nothing about compostskills.
- `scripts/fuzz --replay case.json` plays one case and prints each command and its output.
- `scripts/fuzz --prove` puts the bugs in `tests/fuzz/planted.py` in, one at a time, and exits 2
  when one goes unseen (a few minutes). **Run it after changing what the fuzzer makes, checks or
  knows of**, and add a bug whenever something got past it. A quiet run from a fuzzer that can't see
  proves nothing: two reviews put in 16 bugs that it missed.
- `tests/fuzz/cases/` keeps the smallest case of every failure found so far, with its issue. While
  `open` is true the case must break, and that failure isn't news. **When a fix makes
  `tests/test_fuzz.py` fail because a case no longer breaks, set its `open` to false in that fix's
  pull request**: the case then has to pass from there on. One that breaks another way needs a look:
  after a rename, save the new `signature`; otherwise it is a new failure.
- A known failure hides any other with the same signature. When you add one, make its signature say
  what is special about it (`_shape` in `play.py` does this for headings that are hard to tell
  apart), so an ordinary skill failing the same check is still news.
- `uv run pytest` replays the kept cases, plays a short fixed run, cuts `rule --replace` and
  `install --replace` at every file they touch, and puts OLI-643 (adopt replaced the person's own
  text without a word) back in to show the fuzzer still catches it.
- A failure is often the fuzzer's own mistake. Reproduce it by hand before filing.
- It can't see everything: it reads headings with compostskills' own parser, so a mistake in that
  parser looks right to it (OLI-674, a code block opening on a list item's line). `fit` isn't
  played.

### The weekly run

It works from a clone it can't push to. First put every name that follows `Fuzz: ` in a file, one on a
line: read the titles, bodies and comments of the issues that are open or were turned down, not the
fixed ones. They are filed, and their cases wait for the fix. Then run
`scripts/fuzz --minutes 10 --known <file>`, then `scripts/fuzz --prove`.

- **Both exit 0:** nothing to say.
- **The first exits 1:** `report.md` has the news. For a new failure, play the case again, then do the
  same steps by hand with the released version. File it only if compostskills is wrong, titled
  `Fuzz: <signature>`, with the hand steps, what they printed, and the case as JSON. If an open issue
  has the same cause, comment there instead, with the name on a line of its own as `Fuzz: <signature>`,
  so it isn't news again next week. At most three new issues a run. A kept case that is
  fixed, back, or breaks another way is a comment on its own issue.
- **Either exits 2:** the fuzzer needs work, and a week without news proves nothing. A new failure you
  repeated by hand still counts. What is wrong with the fuzzer shares one issue, titled `Fuzzer: `.
- **The case goes in the repo with the fix:** save it in `tests/fuzz/cases/` as
  `{"issue", "signature", "open", "case"}`.
- **A possible security weakness** follows `SECURITY.md`: never a pull request, a commit or a GitHub
  issue.

## Coverage

Threshold: 100% line and branch coverage, enforced by `fail_under = 100` in `pyproject.toml`. It is
a gate, not a target to pad: when reaching it would take tests that prove nothing, bring the
uncovered lines to the person with a proposed exclusion.

## Mutation

Tool: mutmut, the Python default, offered once there is code to mutate. Status: not run.

## Eval cases

None yet. Merged slices that changed behavior become cases later, kept outside this repo.

## Limits

Ready check: on
