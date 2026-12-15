# Changelog

## 0.2.0

compost can drop `pile.py`'s drift tracking for compostskills. `status --paths --references`
adds compost's reference sources; `diff <source> <path>` shows one upstream file's change;
`advance <source> --to <version>` moves one of compost's own sources on, taking a version as
`status --paths` shows it; `notice [--check]` writes or checks compost's `NOTICE` byte for byte
as `pile.py` does. Every compost source in a manifest is now checked whatever its role. An
input or frozen source with no copyright line is refused, as `pile.py` refuses it, and so is a
`repo` that isn't `owner/repo`, a `pin` that isn't a full version or an empty license, whose form
`pile.py` doesn't check.

## 0.1.0

First release on PyPI. The `compostskills` CLI scans the skills Claude Code can see, brings in
skills from GitHub repos or local folders, keeps remixes with their lineage, shows upstream
changes as update cards you rule on, and installs remixes into Claude Code. MIT licensed.
