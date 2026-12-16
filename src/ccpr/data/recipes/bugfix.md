---
id: bugfix
version: 1
title: Bug fixing
summary: Fix a single bug outside a project flow, test-first.
worktree: true
work_item:
  mode: optional
  types:
    - bug
phases:
  - use: triage
    team:
      - debugger
    outcomes:
      bug: continue
      change_request: "end:change-request"
      not_reproducible: "end:rejected"
  - use: fix
    team:
      - senior-developer
      - devops
  - use: review
    team:
      - code-reviewer
      - senior-developer
  - use: retro
  - use: landing
dod:
  - type: review
    by: debugger
    check: >-
      A regression test reproducing the bug exists, was added before
      the fix, and was confirmed to fail without it (see the fix
      phase's own exit[1] review, which already checked this -- this is
      the recipe's final, independent confirmation, not a repeat of
      that same check from scratch)
  - type: command
    run: tests
  - type: review
    by: code-reviewer
    check: >-
      No unresolved Critical findings remain in this run's review
      report(s). A Critical finding that the report's `### Human
      decisions` section records as left unfixed on the human's explicit
      answer, with the reason as recorded, counts as resolved. A Critical
      finding that breaks a Must rule of the constitution is never
      resolved that way. A Critical finding that breaks a baseline rule
      (`B<n>`) is never resolved that way either.
---
# Bugfix recipe

Fix a single, already-known bug outside a project's own planning flow
-- something found ad hoc, not a story already on a sprint. Five
phases: `triage` reproduces and classifies it, `fix` first checks the
test environment with the shared steps of the `test-env` phase (its
manifest) and then builds a test-first regression test plus the minimal
change, `review` gets it
reviewed and any findings resolved, `retro` reflects on the run
(the shipped library phase -- see the manifest of the `retro` phase), and
`landing` brings the integration branch into the run's branch before the
definition of done (also a shipped library phase -- see
the manifest of the `landing` phase).

## Rules

- **No fix without a failing regression test first.** Red, then green
  -- see the `fix` phase. A fix committed before its test, or a test
  added only to document a fix already made, does not satisfy this
  recipe even if the suite ends up green; `fix`'s own `exit[1]`
  review and this recipe's `dod` both specifically check for it, not
  just that tests pass now.
- **No fix without a runnable test suite.** The `fix` phase starts with
  `test-env/ensure` and `test-env/configure`: a project without a test
  runner gets one, with a smoke test, before the regression test is
  written. A suite that is red before the fix is recorded, not repaired.
- **Minimal fix.** Address exactly the root cause `triage` identified.
  Anything broader -- a refactor, an unrelated cleanup, a second bug
  noticed along the way -- becomes its own work item, not part of this
  run. `fix`'s own exit criterion checks scope, not just correctness.
- **The recipe ends with the reviewed fix, merged into the integration
  branch.** The run builds in its own git worktree on the branch
  `run/<run id>` (`worktree: true`). The definition of done passing
  merges that branch into the integration branch with a merge commit,
  removes the worktree and deletes the branch. Deployment happens the
  project's usual way, outside this recipe -- there is no deploy phase here.
- **Prefer fixing a planned bug where it's already planned.** If the
  bug being reported is already a story or item in an open sprint of a
  project run, say so before starting this recipe and prefer fixing
  it there instead -- `bugfix` is for what isn't already tracked in a
  project flow, not a shortcut around one that exists.

## Work item

`work_item.mode: optional` -- this recipe runs with or without one.
Started with `--work-item <id>`, that id is available to every step via
`ccpr runs --json`'s `work_item` field for referencing in commit
messages; started without one, nothing about the flow changes, only
that reference is absent. `types: [bug]` is enforced by `ccpr runs start`:
it refuses, and writes no run file, when the referenced item does not
exist, is not a `bug`, or is already `done`/`wont-do`. Starting
the run also mirrors the item's state to `in-progress` and assigns it to the
person. The run closing
mirrors it back: `done` on the DoD passing, `open` on an abort or an
early `end:...` outcome (`change_request`/`not_reproducible` below) --
`open` only if the item is still `in-progress`; the assignee stays.

## The three triage outcomes

`triage`'s three outcomes are the only branch point in this recipe
(see the manifest of the `triage` phase): `bug` continues to `fix` once the open decisions of the triage note are answered; both
`change_request` and `not_reproducible` end the run immediately
(`end:change-request` / `end:rejected`) -- there is no path back to
`triage` from later in the run: a passed gate moves the run only to
the next phase in the recipe's own `phases` list.

## The worktree

The code and the tests of `fix` and `review` live in the run's
worktree, `.ccpr-worktrees/<run id>` inside the project; the `tests` command of the
`fix` exit and of the definition of done runs there. `tests`, `lint` and
`commands.setup` must therefore leave only git-ignored output in the
worktree: any other new file makes the definition of done's implicit
`landed` criterion fail. A project without `commands.setup` gets a
warning at `ccpr runs start`, because the worktree has no environment of
its own.

A run that ends at `triage` (`change_request`, `not_reproducible`) is
closed like `ccpr runs abandon`: the worktree is removed unless it holds
uncommitted work, and the branch `run/<run id>` stays, with its delete
command named in the output.
