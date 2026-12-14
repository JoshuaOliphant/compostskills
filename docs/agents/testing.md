# Tests and gates

## Test convention

pytest with uv (Python 3.12+), as approved on OLI-434 (Q1). The dev group is the default, so a
plain `uv run` has pytest, ruff and pyright.

- Tests live in `tests/`, shared fixtures in `tests/conftest.py`: `run_cli` calls `cli.main`
  in-process with a temporary `HOME` and captured output; `user_home` is that home;
  `make_skill` writes a skill folder.
- Sample skills, plugins and upstream repos used as input live in `tests/fixtures/`.
- Each acceptance criterion AC-N maps to a test node id or parametrize id, recorded in the
  issue's AC table.
- Tests touch no network and no real home directory: upstream repos are local fixture git repos,
  and the scan runs against a temporary home.
- BDD feature files: no.

## Gates

`compost:verify` runs these in order and stops at the first failure. CI
(`.github/workflows/ci.yml`) runs the same list, then the smoke command.

| Gate | Command |
|---|---|
| Tests and coverage | `uv run pytest` (coverage options and `fail_under = 100` are in `pyproject.toml`) |
| Lint | `uv run ruff check .` |
| Format | `uv run ruff format --check .` |
| Types | `uv run pyright` |

## Run

Smoke command: `scripts/smoke`. It runs `compostskills scan` against a throwaway home holding one
skill and exits non-zero when the skill isn't listed. Later slices extend it as commands land.

| Feature | How to reach it | Expected result |
|---|---|---|
| scan | `HOME=<tmp> uv run compostskills scan` | each skill listed with its place and origin |

## Coverage

Threshold: 100% line and branch coverage, enforced by `fail_under = 100` in `pyproject.toml`. It is
a gate, not a target to pad: when reaching it would take tests that prove nothing, bring the
uncovered lines to the person with a proposed exclusion.

## Mutation

Tool: mutmut, the Python default, offered once there is code to mutate. Status: not run.

## Eval cases

None yet. Merged slices that changed behavior become cases later, kept outside this repo.
