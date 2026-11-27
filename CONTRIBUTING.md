# Contributing

## Proposing a change

- For anything beyond a small fix, open an issue first and describe the problem you want to solve.
- Send a pull request against `main` of [the public repository](https://github.com/kalza-de/ccpr). It needs tests, and the test suite and `ruff` must be green.
- The public repository is published from the maintainers' source repository, so pull requests are not merged on GitHub. The maintainers review every pull request and either take it over into their source repository in full, in part or adapted, or decline it. An accepted change appears in the public repository with a later release, and the pull request is then closed.

## Workflow

- Test-driven: write a failing test first, make it pass with the simplest change, then refactor with the tests green.
- One TDD cycle per commit.
- Commits follow [Conventional Commits](https://www.conventionalcommits.org/) (`feat:`, `fix:`, `refactor:`, `test:`, `docs:`, `chore:`). The message explains *why* the change is made, not just what. A commit may refer to a GitHub issue, e.g. `fix: reject stale baselines (#123)`.

## Comments and docstrings

Describe current behaviour and why it is that way. Keep history out of production code: no issue or tracker ids, fix passes, review rounds or dates -- that belongs in commit messages. Tests may not carry fix passes, review rounds or dates either. Long rationale goes into an ADR in `docs/adr/`, and the code links to it. A module docstring is roughly: purpose, invariants, and the ADR link if there is one. `tests/test_no_ticket_ids_in_code.py` enforces the id part for `src/ccpr` only.

## Development setup and tests

You need Python 3.12 or newer.

```sh
python3 -m venv .venv && .venv/bin/pip install --upgrade pip && .venv/bin/pip install -e . --group dev
.venv/bin/python -m pytest
```

The dev tools (pytest, pytest-xdist, ruff) are the `dev` dependency group in `pyproject.toml`. The pip upgrade is needed because pip installs a dependency group only from version 25.1 on, and the pip bundled with Python 3.12 is older. The ruff version is pinned there because a ruff upgrade can change the format style and turn the lint check red; changing the pin is a deliberate commit of its own.

If you use ccpr on a ccpr checkout, do not put `.venv/bin` on your PATH or install the working tree as your `ccpr`: a guard broken in the working tree fails closed and blocks the session that should repair it. See [ADR 0009](docs/adr/0009-installation-as-a-python-package.md).

The JSON Schemas under `schemas/` are generated from the dataclasses in `src/ccpr/schema/`. After changing one, regenerate them (development only); `test_schema_drift.py` fails if the committed files drift:

```sh
PYTHONPATH=src .venv/bin/python -m ccpr.schema --write
```

Every hook guard needs a test module under `tests/hooks/` (`tests/test_hook_guard_coverage.py` enforces it).

The suite runs in parallel by default (`-n auto` in `pyproject.toml`); pass `-n0` to run it serially, e.g. when debugging a single test. The ruff lint check runs as part of the suite.

## Architecture decisions

ADRs live in `docs/adr/`, one file per decision, numbered in order.

## Licence

Contributions are licensed under the project's MIT licence, see [LICENSE](LICENSE).
