# 0014 Project file layout

- Status: Accepted 19.11.2026
- Date: 19.11.2026
- Related: IC-228, [ADR 0004](0004-run-state-flow-and-gate-engine.md),
  [ADR 0006](0006-installation-model.md),
  [ADR 0007](0007-recipe-and-phase-model.md),
  [ADR 0009](0009-installation-as-a-python-package.md) (the places they name
  for recipes and phases)

## Context

ccpr wrote its output documents (project documents, review reports, retros,
triage notes, release records) into `docs/`, the directory a project uses for
its own documentation, and kept the project's own recipes and phases in
`.ccpr-local/`. A project's own `docs/reviews/` could not be told from ccpr's,
and the two project-owned places had unlike names.

## Decision

Three places, one per owner and purpose:

| Place | Holds | Written by |
| --- | --- | --- |
| `.ccpr-custom/` | the project's own recipes and phases | the project |
| `.ccpr-docs/` | ccpr's output documents: `project/`, `reviews/`, `retros/`, `bugfix/`, `releases/`, `test-env/` | the agents; the engine commits them |
| `.ccpr-state/` | run state, inbox, work items of the `files` provider | the engine only |

`.ccpr-docs/` is tracked and never ignored. The engine commits these
documents at `ccpr step done` and at a gate pass, and `ccpr step done`
refuses a declared output that git ignores; the gate and the next run read
them from the repository.
`ccpr init` writes no ignore rule for `.ccpr-docs/`, and a test pins it.

There is no automatic migration. A project that still has `.ccpr-local/` or
ccpr's files under the old `docs/` directories gets a loud refusal that names
the `git mv` (or `mv`) commands; nothing is moved for it. Only ccpr's own
files count as old: the fixed project documents and the files named after a
run of the project, so a project's own `docs/reviews/notes.md` stays. The
steps are in the "Upgrading to 0.6.0" section of the
[storage page](../handbook/storage.md).

Decisions taken by the human on 19.11.2026:

1. The grep test that keeps old paths out covers `src/`, `tests/`,
   `README.md`, `docs/handbook/` and `docs/concept.md`. Accepted ADRs get only
   a dated pointer to this record, and history reports stay as written.
2. `ccpr init` stops with the `git mv` message when `.ccpr-local/` exists and
   creates no `.ccpr-custom/recipes`.

## Consequences

- Run files name no `docs/` path and inbox entries keep their location text
  and fingerprint, so both load unchanged after the upgrade.
- A run started before the upgrade gets the refusal at its next command; the
  human runs the named commands and the run goes on.
- The human edits the lines of `.claude/rules/*.md` that name the old paths;
  ccpr does not touch those files.
- A project's own `docs/` files are left alone.
