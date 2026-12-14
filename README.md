# compostskills

Bring in agent skills from anywhere, make your own versions of them, install your versions into
the tools you use, and see what changed upstream where it touches your versions.

This repo is the open core: a Python library and the `compostskills` CLI that wraps it.

## Run

```sh
uvx --from git+https://github.com/JoshuaOliphant/compostskills compostskills scan
```

From a checkout: `uv run compostskills scan`.

## Commands

- `compostskills scan [--project <folder>]...` lists the skills Claude Code can see on this
  computer and where each came from.

Everything compostskills keeps lives in `~/.compostskills`, or in the folder `COMPOSTSKILLS_HOME`
names.
