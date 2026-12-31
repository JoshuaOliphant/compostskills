# Security

compostskills copies agent skills written by other people onto your computer, where your agent
follows them. This page says what it trusts, what it does about the rest, and what stays yours to
decide. It is for people who use compostskills and for anyone, agents included, changing its code.

## Report a problem

Use **Report a vulnerability** on this repo's
[Security tab](https://github.com/JoshuaOliphant/compostskills/security). Only the maintainer sees
it. If the button isn't there, open an issue that says you have a security report, with no details.
One person maintains this, with no promised reply time. Fixes go into the next release, and older
versions aren't patched.

## How it is used

One person runs commands on their own computer, under their own account. There is no server, no
login and no tracking. It keeps everything in `~/.compostskills` (or the folder `COMPOSTSKILLS_HOME`
names). Its own writes elsewhere are for `install`, for a `pile.toml` you name with `--manifest` (and
the `NOTICE` beside it), and for the temporary folders `fit` works in.

What would hurt most, worst first:

1. A skill tells your agent to do harm, and your agent does it.
2. A file from someone else's repo runs because you brought in, compared or installed a skill.
3. A skill's files land outside the folders compostskills writes to.
4. An upstream change gets into your remix without anyone deciding on it.
5. A bad version of compostskills goes out on PyPI.

## What is trusted

| What comes in | Who controls it | Trusted? |
|---|---|---|
| Skills and the repos they come from: text, scripts, file names, licenses, every later change | Their authors, or whoever takes over their account | No |
| `~/.compostskills`, and any `pile.toml` you name | You | Yes. Read someone else's `pile.toml` before you use it |
| A project you name with `fit --project`, and its tasks file | You | Yes, so name only a project whose code you'd run yourself. Its setup command runs on your computer as you, the first time before the preview asks |
| Your `git`, your `claude`, their settings and sign-ins, and your environment | You | Yes |

## What compostskills does

- **It doesn't run what it brings in.** Apart from `fit` (below), its commands copy and compare
  files, and the only programs they start are your `git`, for `scan` your `claude`, and for `update`
  the `uv` or `pipx` you installed compostskills with, which fetches and runs its newest version from
  where that tool gets its packages (PyPI, unless you set another place). A script in a skill is installed as it came, able to run if it was before, and compostskills never runs it.
- **It keeps a skill's files inside the skill's folder.** A skill holding a link that leads outside
  it, a link to a folder, or anything that isn't a plain file is refused, and nothing is added.
  Anything named `.git` or `.DS_Store` is left out.
- **Its garden only shows.** `garden` puts the names and the text of your skills on a page you open in
  your browser. They go in as text, and the page forbids any script but its own and any network.
- **It checks its snapshots.** Each is checked when it's opened, and one that no longer matches what
  was stored isn't used.
- **It changes your remix only when told to.** `status` shows changes and applies none. Only `adopt`
  takes one, and it stops before replacing your own text unless you add `--replace`. `advance` won't
  move a source on while one of its update cards has no ruling.
- **It won't install over what it didn't write.** A folder without its marker, or one changed since
  it was installed, is left alone unless you add `--replace`, which keeps a snapshot first. A link,
  or a folder holding a `.git`, is never replaced.
- **It stores no sign-in.** `git` uses the one you already have. `fit` copies Claude Code's sign-in
  file, when there is one, into a temporary folder for each run and removes it when the run ends.

## What it doesn't protect you from

- **What a skill says.** compostskills doesn't judge skills, and `add`, `remix` and `install` don't
  warn about what's in one. A skill with no scripts can still tell your agent to run commands. Once
  installed, it has whatever access your agent has.
- **An agent that runs compostskills for you.** `status` and `diff` show it upstream's new text
  before anyone has decided on it, and it can rule and install without asking you.
- **A change with no warning on it.** "Adds or changes code" on an update card is a hint, worked out
  from file names and whether a file can run. A card without it isn't a safe card.
- **A skill you try with `fit`.** Treat `fit` as running the skill on your computer, as you. Its
  limits (a throwaway copy, a fresh settings folder, a sandbox with no network for the agent's shell
  and for each check) keep the test fair and make harm less likely. They aren't a security
  boundary, and Claude Code's docs say
  [its sandbox isn't one](https://code.claude.com/docs/en/sandboxing) either. Don't use `fit` to
  find out whether a skill is safe.
- **Someone already on your computer.** Another account on a shared one may be able to read your
  skills, and anyone who can write to your account can change them.
- **A huge repo.** Nothing limits the size of a download.

## What you decide

- **Which skills to bring in.** Read the whole skill, scripts too, before you install it or try it
  with `fit`. For one you don't trust yet, use a container or a virtual machine.
- **Which changes to adopt.** Read each card as you would read the skill. For an author you don't
  trust, read the files themselves before you adopt.
- **What your agent may do without asking.** That setting matters more than anything here. Some
  tools, Claude Code included, let a skill's own header allow actions without asking, so read that
  part too.
- **Where `~/.compostskills` goes.** It holds copies of skills from private repos too, so anyone
  you share or sync it with can read them.

## For anyone changing the code

Keep these boundaries. A change that weakens one needs the maintainer's yes:

- Fetched files are data. Never run, import or source one, and never put text from one into a shell
  command.
- Every skill folder goes through the checks in `store.py` before its files are stored, copied or
  installed (`fit` checks once, when it plans). Code that writes into a remix refuses links on the
  way, and an install never replaces one.
- Nothing tells a person that a skill is safe.
- Once an agent has worked in a copy, nothing from it runs outside the sandbox. `run_check` in
  `fit/copies.py` is the only way to run a check, and `fit` refuses to start without a sandbox.
- Only `install` writes to a tool's skills folder, and only `fit` hands a skill to an agent.

These aren't boundaries, so don't add defenses for them: there is no login, rate limit or encryption
to build, because there is no server. Beyond the checks above, don't block a folder or a project the
person has named themselves, and don't ask them again about it.

**Releases.** Landing a new version number on `main` publishes it to PyPI, so anyone who can change
`main` can release. PyPI trusts the release workflow itself, and the repo holds no PyPI token. Treat
an edit to `src/`, `tests/`, `scripts/`, `.github/workflows/`, `pyproject.toml` or `uv.lock` as a
change to every user's computer: each one ships in the release or runs while it's made. A pull
request from a fork can't publish, because the release workflow runs only on `main`.

**The ready check.** `.github/workflows/compost-ready.yml` downloads compost at one pinned commit and
runs its script with a token that reads pull requests and writes commit statuses, nothing else. It runs
nothing from the pull request. A pull request can change that file, so the `compost/ready` status
only informs: it guards nothing.
