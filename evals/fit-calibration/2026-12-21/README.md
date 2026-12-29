# Fit test calibration, Dec 21 2026

The first real run of `compostskills fit` (OLI-539, the calibration AC-17 of OLI-533 asks for).
It runs two fit tests on three bug fixes cut from
[python-humanize/humanize](https://github.com/python-humanize/humanize)'s merged history:

- **systematic-debugging** from [obra/superpowers](https://github.com/obra/superpowers), picked
  beforehand as likely to help on bug fixes.
- **brand-guidelines** from [anthropics/skills](https://github.com/anthropics/skills), a decoy
  about Anthropic's brand colors and type.

`prereg.toml` says what counts, and was committed before any real run. On Dec 28, still before any
real run, the kit moved from compostskills 0.4.4 to 0.7.0; `[[deviations]]` there says what changed.

## Run it

On a Mac with Claude Code, `git`, `uv` and `python3`.

Each run gets a fresh Claude Code settings folder, which can't see the sign-in in your Mac's
Keychain, so make a token for it first. This opens your browser and prints a token that uses your
own Claude plan:

```sh
claude setup-token
```

Run this, paste the token (nothing shows as you paste) and press Return:

```sh
read -rs CLAUDE_CODE_OAUTH_TOKEN && export CLAUDE_CODE_OAUTH_TOKEN
```

If `ANTHROPIC_API_KEY` or `ANTHROPIC_AUTH_TOKEN` is set too, Claude Code uses that instead and may
bill it. `unset` it to use your plan.

Then, in the same terminal:

```sh
git clone https://github.com/JoshuaOliphant/compostskills ~/compostskills-kit &&
  ~/compostskills-kit/evals/fit-calibration/2026-12-21/run.sh
```

If you cloned it before, bring it up to date first, since an older copy runs an older version:
`git -C ~/compostskills-kit pull`, then the second line above.

Each fit test shows a preview (arms, tasks, 12 runs, the $5 ceiling, the skill's code) and asks
before it starts. Answer `y` both times. It works in `~/compostskills-calibration` with its own
compostskills folder, so your own remixes are untouched. Running it again skips a fit test that
already finished.

The reports land in `results/` here. Send them back to score against `prereg.toml`.

## The tasks

| Task | Starts at | Check |
| --- | --- | --- |
| naturalsize-rollover | 7574e0c (before #329) | the fix's `tests/test_filesize.py` |
| intword-carry | f971127 (before #346) | the fix's `tests/test_number.py` |
| fractional-whole | e1a5c7c (before #354) | the fix's `tests/test_number.py` |

The checks live in `project/.compostskills/checks/`, so the agent never sees them.
