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
code: no ticket ids, fix passes, review rounds or dates -- that belongs in
commit messages. Long rationale goes into an ADR in `docs/adr/`, and the
code links to it. A module docstring is roughly: purpose, invariants, and
the ADR link if there is one. `tests/test_no_ticket_ids_in_code.py`
enforces the ticket-id part for production code.

## Running tests

```sh
python3 -m venv .venv && .venv/bin/pip install -e . pytest pytest-xdist ruff
.venv/bin/python -m pytest
```

The suite runs in parallel by default (`-n auto` in `pyproject.toml`); pass
`-n0` to run it serially, e.g. when debugging a single test. The ruff lint
check runs as part of the suite.

## Architecture decisions

ADRs live in `docs/adr/`, one file per decision, numbered in order.
