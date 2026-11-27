# Contributing

## Workflow

- Test-driven: write a failing test first, make it pass with the
  simplest change, then refactor with the tests green.
- One TDD cycle per commit.
- Commits follow [Conventional Commits](https://www.conventionalcommits.org/)
  (`feat:`, `fix:`, `refactor:`, `test:`, `docs:`, `chore:`). The message
  explains *why* the change is made, not just what. A ticket id may end the
  subject line, e.g. `fix: reject stale baselines (IC-123)`.

## Comments and docstrings

Describe current behaviour and why it is that way. Keep history out of
production code: no ticket ids, fix passes, review rounds or dates -- that
belongs in commit messages. Tests may carry ticket ids; fix passes, review
rounds and dates stay out of tests as they do out of production code. Long
rationale goes into an ADR in `docs/adr/`, and the code links to it. A module docstring is
roughly: purpose, invariants, and the ADR link if there is one.
`tests/test_no_ticket_ids_in_code.py` enforces the ticket-id part for
`src/ccpr` only.

## Running tests

The `ccpr` on PATH, which runs the hooks and the engine in a Claude Code
session, is the installed, tagged package; the working tree is only the
workpiece. Never install the working tree as that tool and never put
`.venv/bin` on PATH for a session: a guard broken in the working tree would
fail closed and block the session that should repair it. The usual accidental
way is activating the venv (`source .venv/bin/activate`) in the shell that
starts Claude Code: the editable install creates `.venv/bin/ccpr` (the console
script in `pyproject.toml`), which then shadows the installed tool. The editable
install in `.venv` below exists only so the tests run against the working
tree. A change becomes active for sessions through a new tag, a reinstall
and `ccpr init` in the project, see [README](README.md#update).

```sh
python3 -m venv .venv && .venv/bin/pip install -e . pytest pytest-xdist ruff==0.17.5
.venv/bin/python -m pytest
```

The ruff version is pinned: a ruff upgrade can change the format style and turn the lint gate red, so it is a deliberate commit that changes this line and `commands.setup` together.

The JSON Schemas under `schemas/` are generated from the dataclasses in
`src/ccpr/schema/`. After changing one, regenerate them (development
only); `test_schema_drift.py` fails if the committed files drift:

```sh
PYTHONPATH=src .venv/bin/python -m ccpr.schema --write
```

Every hook guard needs a test module under `tests/hooks/`
(`tests/test_hook_guard_coverage.py` enforces it).

The suite runs in parallel by default (`-n auto` in `pyproject.toml`); pass
`-n0` to run it serially, e.g. when debugging a single test. The ruff lint
check runs as part of the suite.

## Architecture decisions

ADRs live in `docs/adr/`, one file per decision, numbered in order.
