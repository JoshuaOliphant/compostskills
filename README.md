# compostskills

Bring in agent skills from anywhere, make your own versions of them, install your versions into
the tools you use, and see what changed upstream where it touches your versions.

This repo is the open core: a Python library and the `compostskills` CLI that wraps it.

## Run

```sh
uvx compostskills scan
```

Or install it with `uv tool install compostskills` (or `pipx install compostskills`). From a
checkout: `uv run compostskills scan`.

Bringing skills in from GitHub needs git 2.40 or newer on the computer.

## Commands

- `compostskills scan [--project <folder>]... [--json]` lists the skills Claude Code can see on
  this computer and where each came from: personal skills, each project's skills, and the skills
  inside installed plugins. Plugin skills are read through the `claude` command; without it, the
  scan lists the rest and says why plugins were skipped. `--json` prints one JSON document.
- `compostskills add owner/repo [--name <name>]` brings in every skill in a GitHub repo (any
  folder holding a `SKILL.md`) at its newest version, and records that version, the license and
  its copyright line. A license file that only names the MIT License by its title reads "MIT (by
  name only)". A repo with no license file is added with a warning: you can remix its
  skills for yourself, but remixes of it can't be shared. Private repos work with whatever
  sign-in git already has on the computer (`gh auth setup-git` sets one up); compostskills
  stores none. It never writes into a tool's skills folder.
- `compostskills add --path <folder> [--name <name>]` brings in the skills in a folder (any folder
  in it holding a `SKILL.md`) and keeps an exact snapshot of each. A skill holding a link that
  leads outside it, or anything that isn't a plain file, is refused and nothing is added. Each
  snapshot is checked whenever it is read; one whose files no longer match is reported as damaged
  and never used.
- `compostskills add --path <folder> --from owner/repo/path/to/skill [--at <version or day>] [--as <remix>] [--name <source>]`
  links a skill you copied and edited by hand to where it came from (`--from owner/repo` for a
  skill at the top of a repo). It brings in the upstream skill at its newest version, as
  `add owner/repo` does (or at the version `--at` names, or the one a source it joins is at), and records a copy of your folder as a remix of it in
  `remixes/<remix>/`, named after your folder unless `--as` names it; `--name` names the source.
  In `lineage`, sections whose text still matches upstream show as unchanged and the rest as
  edited or yours; upstream sections your copy doesn't have show as removed from your remix or no
  longer in your remix, so their later changes still reach you. Your own folder is never changed, and its `.git` is never copied.
  Add `--at <version or day>` when your copy started from an earlier version: a version as
  `status` shows it (12 characters or more), or a day such as `--at 2026-11-24` for the newest
  version on or before it. The source is recorded at that version, so the next `status` shows
  every update card since, and `lineage` no longer counts upstream's later changes as your
  edits. A second skill from the same repo joins the source already recorded for it, at the
  version that source is at, so `status` reports the repo once; give `--name` to keep a link
  under a source of its own. After joining, run `status` again before `advance`.
- `compostskills remix <skill> --as <name>` makes your own editable copy of a skill, from its
  newest snapshot, in `remixes/<name>/`, and records where each section came from. A section is
  the frontmatter, the text before the first heading, each heading with its text, or any other
  file in the skill. The name must be new: an existing remix, or anything already in its folder,
  is refused and nothing changes.
- `compostskills lineage <name>` lists each section of a remix as unchanged or edited (from the
  skill), yours, removed from your remix, or no longer in your remix (a heading you renamed,
  keeping at least half of its text). After a fit test of the remix, it ends with one line: the
  last fit test's date, the upstream snapshot it tested, and each verdict.
- `compostskills status` checks every source's upstream. For each section a remix took that
  changed upstream since the version you brought in, it shows an update card: upstream's change,
  whether you edited that section, and "Adds or changes code" naming any changed file that can
  run. A section or file upstream added, or removed from what your remix took, gets a card too
  ("new in upstream", "removed upstream"); a renamed heading is two cards, one of each. A change
  to a part your remix never took, or a whole skill gone upstream, gets a one-line note, also
  naming code it adds or changes. A card you have ruled on shows "Ruled: adopt." (or adapt,
  ignore) under it. Changed files
  outside those skills are listed once under "Changes that feed nothing of yours". A local
  folder shows "no upstream to watch". It reads only the skills the source was brought in for,
  records the version it compared against, for rulings later, and moves nothing on by itself.
  A source it can't check takes one line on stderr, the rest still show, and it exits 2.
  compostskills never runs a file it fetched.
- `compostskills rule <remix> <section> adopt|adapt|ignore --note "<why>"` rules on one update
  card. Adopt puts upstream's version in your remix (a new section goes after the one before it
  upstream, or at the end; a removed one goes); adapt and ignore leave your remix as it is, for
  you to edit or not. Each ruling is logged with its note, the date and both versions, and is
  never changed. A section is named by its heading, or a file by its path (`file:<path>` when a
  heading has the same name).
- `compostskills advance <source>` moves a source on to the version status last compared
  against, once every card for it has a ruling; it lists the cards still waiting and refuses
  otherwise. Your remixes' lineage then follows that version, so the next status shows only
  what changed after it.
- `compostskills --manifest <pile.toml> status --paths [--references]` is compost's own view of
  its upstreams: for each source with role `input`, the files changed since the version it was
  brought in at, under each target they feed, then the ones that feed nothing in compost. With
  `--references` the reference sources join, labelled as such. It finds the same changes as
  compost's `pile.py status`; it lists targets by name and every file that feeds nothing, where
  `pile.py` puts skills first and stops at 20. Every compost source is checked first, whatever
  its role: every field `pile.py` requires, a known role and a copyright line for input and
  frozen sources, as `pile.py` checks, and also the form of each, which `pile.py` doesn't check
  (`repo` as `owner/repo`, `pin` as a full version, a license that isn't empty, `feeds` as a
  table of lists); a manifest that fails is refused before any upstream is read.
- `compostskills --manifest <pile.toml> diff <source> <path> [--to <version>]` shows how one file
  of a compost source changed upstream since the source's version, up to the newest or to
  `--to`, as a unified diff headed with both versions. A new or removed file shows against
  nothing, an unchanged one says so, and a file that isn't text says it changed.
- `compostskills --manifest <pile.toml> advance <source> --to <version>` moves one of compost's
  own sources on to `<version>`, given as `status --paths` shows it (12 characters) or in full.
  It rewrites only that source's version line, as `pile.py advance` does, and refuses a version
  upstream doesn't have, one that could mean more than one, or a line it can't find once.
- `compostskills --manifest <pile.toml> notice [--check]` writes compost's `NOTICE` beside the
  manifest, byte for byte as `pile.py notice` does: each input and frozen source with its
  license and copyright line, then the MIT text when any is MIT. `--check` writes nothing and
  exits 1 when the `NOTICE` is missing or out of date.
- `compostskills install <remix> --tool claude-code [--project <folder>] [--replace]` writes a
  remix into Claude Code's skills: your personal skills in `~/.claude/skills/<remix>`, or a
  project's in `<folder>/.claude/skills/<remix>`. For any other tool, `install <remix> --to
  <folder> [--replace]` writes it into `<folder>/<remix>`, where `<folder>` is the folder your
  tool keeps a folder per skill in; the folder must already exist, and can't be inside
  compostskills' own folder. Everything below holds for `--to` as well. Beside the remix's files it writes a `NOTICE`
  naming each source the remix came from, its license and copyright line (with the MIT text when
  a source is MIT; a remix's own `NOTICE` follows it), and a `.compostskills.json` marker. Run it
  again after editing the remix and the installed copy matches it, files you deleted included;
  nothing else in the folder changes. It never writes over a folder compostskills didn't install,
  or one it installed that was changed since: with `--replace` it first keeps that folder as a
  snapshot of a local source named `replaced:<tool>:<place>:<remix>`, so it can be restored. A
  link or a file where the skill would go, or a folder holding a `.git`, is never replaced. Files
  that can run are copied like any other file and never run. An unknown tool is refused with the
  list of supported tools. Copying `~/.compostskills` to another computer and installing there
  gives the same folder.
- `compostskills fit <remix or skill> --project <folder> [--sections] [--ceiling <dollars>] [--yes] [--json]`
  runs a fit test of a remix or skill on your own tasks: no skill, the upstream version, and your remix
  when you name one, each on every task twice. The tasks live in
  `<folder>/.compostskills/tasks.toml`, each a prompt and a command that checks the work, with an
  optional version to start from; files only a check should see go in
  `.compostskills/checks/<task>/`, and an optional `setup` command runs first. Each check is
  tried once on a clean copy of the project's saved files (never your unsaved edits or untracked
  files), and a task that already passes is left out. The preview names the arms, the tasks, the
  number of runs, the cost ceiling ($5 unless `--ceiling` says) and any code in the skill the
  agent may run, then asks before going on.

  Each run is your own Claude Code (`claude -p`) working one task in a fresh copy, with that arm's
  skill or none, and nothing personal: a fresh home and settings folder for every run (your login
  is copied in for the run and removed after), no personal skills, plugins, settings or tool
  servers, reads and writes kept to the copy, and its shell sandboxed with no network and no
  reading of your Claude settings, compostskills' own folder, your project or the usual places
  sign-in secrets are kept, or not started at all where Claude Code has no sandbox. The task's check command decides each run; a
  run that ends on a model service error is run once more, and a run that still ends on an error
  counts as neither a pass nor a fail. Runs go round by round and stop as
  soon as no remaining run could change a verdict, so a clear answer costs fewer runs. The
  report gives each arm's passes per task, cost and time, and its verdict against no skill (and,
  for a remix, the remix against upstream by the same rule):
  helps (2 or more passes ahead, no task behind), hurts (2 or more behind), or too close to
  call, or not enough runs when the runs that counted can't settle it (runs the ceiling stopped,
  or that ended on an error, count as neither a pass nor a fail). A run that reports no cost is
  named, never counted as zero, and counts toward the ceiling as all it was allowed to spend.
  Spending stops at the ceiling (exit 2), and a failed sign-in stops every run (exit 1). `--json` prints the report as
  one JSON document. The report also lists each of the skill's files and in how many runs the
  agent opened it, from the runs' own records. `--sections` adds one arm per top-level section of
  SKILL.md (the intro, and each heading at the shallowest level with everything under it; for a
  skill with one `# Title` over its `##` sections, each `##` section, and the title's own text), each
  running the skill with only that section taken out and weighed against the whole skill (your
  remix, or upstream when there is none): "taking it out hurt" names a section worth keeping in a
  remix. Every fit test that ran keeps its full report in `fits/`, named by date,
  and a record in `pile.toml` that `lineage` reads.

Everything compostskills keeps lives in `~/.compostskills`, or in the folder `COMPOSTSKILLS_HOME`
names: snapshots in `snapshots/`, downloaded repos in `cache/upstream/`, remixes in `remixes/`,
fit reports in `fits/`, and each source, the snapshots taken from it, each remix's lineage, each install and each fit test in `pile.toml`, under its
`[compostskills]` table. Anything else in `pile.toml` (compost's own settings) is left as it was.

`compostskills --manifest <path> <command>` uses another `pile.toml`, such as compost's own,
which must already exist. compostskills keeps every other line of the file as it was and in order
(adding at most a missing final line ending and one blank line), writes its own `[compostskills]`
tables at the end of the file, and refuses to save if the rest of the file would read back
differently. compost's `pile.py` still reads the file.
