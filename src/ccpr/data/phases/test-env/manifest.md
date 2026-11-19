---
id: test-env
title: Test environment
tags:
  - test-env
team:
  - devops
inputs: []
outputs:
  - .ccpr-docs/test-env/{run}-test-env.md
may_change:
  - ccpr.config.yml
steps:
  - ensure
  - configure
exit: []
---
# Test environment

Shared steps that check whether the project can run its tests and set the
test environment up when it cannot. They are not a phase of a recipe: the
phases that need a runnable test suite (`p4-planning`, `fix`) reference
the steps as `test-env/ensure` and `test-env/configure`, and keep their own
exit criterion `command: tests`, which is where a missing or red suite
stops the run. A phase of its own would only add a gate stop.

## Who does what

- `ensure` (`devops`) runs the configured `tests` command and sets up a
  runner and a smoke test when there is none. It proposes the commands and
  does not edit the config.
- `configure` (orchestrator) writes the confirmed commands into
  `ccpr.config.yml` with the human, or does nothing when there is nothing
  to change.

## Why `may_change` and no exit

`ccpr.config.yml` is a protected path of the gate's default `unchanged`
check; the phases that use the steps carry the same `may_change`, because
a step reference does not inherit it. The container has no exit criterion
of its own: the using phase's exit decides.

## Where the steps are used

`p4-planning` (after `setup`, before `create-items`) and the `fix` phase
of the `bugfix` recipe (before `implement`). The record file
`.ccpr-docs/test-env/{run}-test-env.md` is written by `ensure`.
