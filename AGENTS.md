# compostskills

compostskills lets people bring in AI agent skills from anywhere, remix them, use their versions
in any tool, and see what changed upstream since they last looked. This repo holds the open core:
a Python library and the `compostskills` CLI that wraps it. It grows out of compost's `pile.toml`
and `turn` (https://github.com/JoshuaOliphant/compost).

## Agent skills

Code work here goes through the compost skills: setup, spec, slice, build or implement, verify,
review, finish, then retro. Pull requests open as drafts; agents merge their own once reviewed
and tested, and ask the person first only about something particularly important. Specs go to
the person for review before slicing.

### Issue tracker

Linear, team OLI, project compostskills. See `docs/agents/issue-tracker.md`.

### Domain docs

Single context: `CONTEXT.md` and `docs/adr/` at the root. See `docs/agents/domain.md`.

### Core docs

See `docs/agents/docs.md`.

### Tests and gates

pytest with uv; gates and the smoke command in `docs/agents/testing.md`.

### Observability

None (local CLI). See `docs/agents/observability.md`.

### Security

What is trusted, which boundaries to keep and which defenses not to add: `SECURITY.md`. Read it
before a change that touches fetched files, paths, `fit` or a release.

### Ready check

A pull request is ready only when its `compost/ready` status passes, and `compost:finish` gets it there. A session without compost leaves the pull request a draft and says what is missing: verify, review, or both.

## Conventions

- When you mention a Linear issue or PR number, add a few words on what it is for.
- Any UI (a web page, the editor, a dashboard) is built with the `impeccable:impeccable` skill.
- The product uses no git words (commit, branch, merge) in anything a user reads.

## Release

Bump `version` in `pyproject.toml` and add its entry to `CHANGELOG.md` in a PR, newest first, under
`## <version> - YYYY-MM-DD` (the UTC day it goes out, as PyPI dates it). The tests fail on a version
with no dated entry. A change merged ahead of its release waits under `## Not released yet` at the
top, and the release PR turns that into the version's entry. Write the entry for the people who use
compostskills: it is also the text of the version's GitHub release. Merging the PR is the release:
on every push to main, `.github/workflows/release.yml` runs `scripts/release-check`, and when that
version isn't on PyPI yet it runs the CI gates, publishes through trusted publishing (the `pypi`
environment; the repo holds no PyPI token), tags the commit `v<version>`, and gives the tag a GitHub
release with that entry (`scripts/github-release`). A push whose version is already on PyPI
publishes nothing. Nobody pushes tags by hand: if the Tag job fails after a publish, re-run that
failed job from the Actions page, since later pushes skip it.

## Claude plugin

`plugin/` is the plugin for Claude's plugin directory: one skill that teaches Claude to use the CLI.
The directory refuses hooks, scripts and package installs from an organization without its Verified
status (its portal's report on compost, Dec 19, 2026), so nothing in it runs or installs anything, and
the skill sends people to the install steps for the CLI. `tests/test_plugin.py` holds it to that, and
checks that the CLI takes every command it names. When a command changes what it does or says, read
the skill again. The plugin has its own `version` in
`plugin.json`: raise it with each change to `plugin/` once the plugin is listed. It has nothing to do
with a release of the CLI. `claude plugin validate ./plugin --profile directory --strict` runs some of
the directory's checks. Only its portal runs them all.

## Website

`website/` is compostskills.com, static files with no build step, served by the Cloudflare Pages
project `compostskills-preview`. `.github/workflows/site.yml` deploys it when a change touches
`website/`: a push to main goes to production, a pull request gets a preview address in the run's
summary. It needs two repo secrets, `CLOUDFLARE_API_TOKEN` (Account > Cloudflare Pages > Edit) and
`CLOUDFLARE_ACCOUNT_ID`; without them the job says it skipped and stays green.

`DESIGN.md` says how the site looks and why. `scripts/cover.py` draws its fern and the repo cover:
run `uv run scripts/cover.py` after changing the script, the mark (`frond.svg`), the font, or a
color in `styles.css` that the script also names. The README shows the cover from its address on main, because PyPI shows the
same README and can't read a relative path.
