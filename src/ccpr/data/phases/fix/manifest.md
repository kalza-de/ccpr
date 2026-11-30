---
id: fix
title: Fix
tags:
  - bugfix
team:
  - senior-developer
  - devops
inputs:
  - .ccpr-docs/bugfix/{run}-triage.md
outputs:
  - .ccpr-docs/test-env/{run}-test-env.md
may_change:
  - ccpr.config.yml
steps:
  - test-env/ensure
  - test-env/configure
  - implement
exit:
  - type: command
    run: tests
  - type: review
    by: debugger
    check: >-
      a regression test was added that reproduces the bug the triage
      note describes (it would fail without the fix -- not merely
      present), and the fix is minimal and scoped to the root cause the
      triage note names, not a broader change riding along with it
---
# Fix phase

The fix builds on the human's answers in the triage note's `Human Decisions` section.

The phase opens with the shared steps `test-env/ensure` and
`test-env/configure` (the manifest of the `test-env` phase): `devops` runs
the configured tests in the worktree and sets up a runner and a smoke test
when there is none, and the orchestrator puts the proposed commands into
`ccpr.config.yml` with the human. A suite that runs and is red on the
unfixed tree does not stop them, because the bug is the reason for the run:
`ensure` records `present, red before the fix` and `implement` starts.
A suite that hits the tool timeout is recorded as `present, timed out`, with
no baseline, and `implement` starts; failures of `exit[0]` that were red on
the unfixed tree are filed, the others are fixed.
`exit[0]` of this phase still needs the suite green.

`senior-developer` builds the fix, test-first: a regression test that
reproduces the bug (confirmed red), then the minimal change that makes
it pass (green). The recipe's "no fix without a failing regression
test first" rule (see the `bugfix` recipe) is enforced here, not
mechanically -- `command: tests` only proves the suite is green *now*,
it cannot tell a fix that was written test-first from one where the
test was added after the fact to document it. That distinction needs a
reader, which is exactly what `exit[1]`'s review criterion is for.

## Judge: why `debugger`, not `code-reviewer`

`debugger` wrote the triage note this phase works from -- it already
knows the claimed root cause and can tell whether the regression test
actually exercises it, or exercises something adjacent that happens to
also fail. `code-reviewer` gets its own, later look at this same diff
in the `review` phase, checking a different thing (general code
quality, security, scope creep) with a different lens; using it here
too would just repeat that pass early instead of adding a check this
phase actually needs. `debugger` was never a member of *this* phase's
team, so no `fresh: true` is needed for it to judge here.
