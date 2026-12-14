# Tests and gates

## Test convention

pytest, by stack default: the repo has no code yet, and the spec (OLI parent issue for the core
library and CLI) records Python 3.12+ with uv as an assumption the person can overturn. If it is
overturned, rerun `compost:setup` before the first slice is built.

- Tests live in `tests/`, shared fixtures in `tests/conftest.py`.
- Sample skills, plugins and upstream repos used as input live in `tests/fixtures/`.
- Each acceptance criterion AC-N maps to a test node id or parametrize id, recorded in the
  issue's AC table.
- Tests touch no network and no real home directory: upstream repos are local fixture git repos,
  and the scan runs against a temporary home.
- BDD feature files: no.

## Gates

`compost:verify` runs these in order and stops at the first failure. They become real gates with
the first slice, which adds `pyproject.toml` and CI.

| Gate | Command | Status |
|---|---|---|
| Tests and coverage | `uv run --group dev pytest` | not yet runnable (no code) |
| Lint | `uv run --group dev ruff check .` | not yet runnable (no code) |
| Format | `uv run --group dev ruff format --check .` | not yet runnable (no code) |
| Types | `uv run --group dev pyright` | not yet runnable (no code) |

## Run

Smoke command: none yet, because there is no CLI. The first slice adds `scripts/smoke`, which
runs `compostskills scan` against a fixture home and `compostskills status` against a fixture
upstream, and exits non-zero on failure.

| Feature | How to reach it | Expected result |
|---|---|---|
| (filled in by the first slice) | | |

## Coverage

Threshold: 100% line coverage, enforced by `fail_under = 100` once `pyproject.toml` exists. It is
a gate, not a target to pad: when reaching it would take tests that prove nothing, bring the
uncovered lines to the person with a proposed exclusion.

## Mutation

Tool: mutmut, the Python default, offered once there is code to mutate. Status: not run.

## Eval cases

None yet. Merged slices that changed behavior become cases later, kept outside this repo.
