---
id: change-build
title: Build the change
tags:
  - implementation
team:
  - senior-developer
inputs: []
outputs: []
steps:
  - plan
  - build
exit:
  - type: command
    run: tests
  - type: command
    run: lint
  - type: review
    by: qa-tester
    check: >-
      The diff of this phase implements the run's work item within its
      scope: every acceptance criterion it took on is met; new or changed
      behaviour has a test that would fail without the change; when the
      item removes a mechanism, that mechanism's tests are deleted rather
      than adapted; nothing outside the item's scope rides along; a test
      that cannot fail, or a new or changed behaviour of this run without
      a test, fails this criterion and is not a note
---
# Change build phase

`senior-developer` first plans the run's work item (step `plan`), then
implements it test-first (step `build`). The work item is the
specification: its description and acceptance criteria say what to do, and
its scope is the limit.

## The gate

- `tests` and `lint` re-run the project's configured commands.
- `qa-tester` judges the diff against the work item. It is not on this
  phase's team, so no `fresh: true` is needed. It has no shell: the
  orchestrator hands over the work item's text and the diff of this phase:
  `iteration_base..HEAD` (`iteration_base` from `ccpr status --json`) for
  a run without a worktree; for a run in a worktree the review range of
  `ccpr status --json` (`<base>...<head>`), since `iteration_base..HEAD`
  of the main checkout holds none of the run's code. This phase is the
  run's first, so that range is this phase's work, earlier iterations
  included.

## Removals

Some items remove a mechanism instead of adding one. Then "test-first"
means: the mechanism's own tests go with it, and a test that turns red
because of the removal is deleted if it tested the removed mechanism, not
adapted to keep it alive. Anything else that turns red is a real
regression.
