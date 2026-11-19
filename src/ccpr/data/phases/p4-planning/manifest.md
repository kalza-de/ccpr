---
id: p4-planning
title: Planning
tags:
  - planning
team:
  - project-planner
  - devops
inputs:
  - .ccpr-docs/project/concept.md
  - .ccpr-docs/project/architecture.md
  - .ccpr-docs/project/ux.md
  - .ccpr-docs/project/security.md
  - .ccpr-docs/project/validation.md
outputs:
  - .ccpr-docs/project/plan.md
  - .ccpr-docs/test-env/{run}-test-env.md
  - .ccpr-docs/retros/{run}-{phase}-{iteration}.md
may_change:
  - ccpr.config.yml
  - .claude/rules/**
steps:
  - backlog
  - setup
  - test-env/ensure
  - test-env/configure
  - create-items
  - retro/reflect
exit:
  - type: artifact
    path: .ccpr-docs/project/plan.md
    sections:
      - Backlog
      - Order
      - Setup
      - Plan Decision
      - Open Questions
  - type: workitems
    check: epic-planned
  - type: command
    run: tests
  - type: artifact
    path: .ccpr-docs/retros/{run}-{phase}-{iteration}.md
    sections:
      - What happened
      - Went well
      - Went wrong
      - Instincts
      - Proposals
  - type: review
    by: system-architekt
    check: >-
      judging by the item listing pasted into `## Plan Decision`, the created
      items cover the MVP features of .ccpr-docs/project/concept.md, the flows of
      .ccpr-docs/project/ux.md (if it has a UI) and every security control of
      .ccpr-docs/project/security.md that needs implementation (each as a story or
      as an acceptance criterion of one, as `## Backlog` says); each item has
      testable acceptance criteria and fits one sprint; the order in
      `## Order` respects the dependencies of .ccpr-docs/project/architecture.md;
      the commands shown in `## Plan Decision` fit the stack and the test
      strategy
  - type: manual
    check: "The human accepted the backlog, the order and the commands as written in .ccpr-docs/project/plan.md"
---
# Planning phase

P4 of a software project: "what do we build first, and can we build it at
all?" It produces one document, `.ccpr-docs/project/plan.md` -- one per project,
not per run. A follow-up run overwrites it; git keeps the history. It also
creates the backlog items under the run's epic and puts the project's
build and test commands into `ccpr.config.yml`.

Sprint planning (which items go into the next iteration) is not part of
this phase.

## Input

`concept.md` (features, milestones), `architecture.md` (stack, test
strategy, infrastructure), `ux.md` (which may be "not applicable"),
`security.md` (controls and threat coverage) and `validation.md` (accepted
risks).

## Who does what

- `backlog` (`project-planner`) proposes the backlog: stories and tasks
  derived from the MVP features, the UX flows and the security controls,
  each with acceptance criteria, sized for one sprint, plus the order.
  `project-planner` has no shell, so it cannot create work items: it only
  proposes.
- `setup` (`devops`) makes the project buildable (layout, CI, linter) and
  proposes the `commands` for `ccpr.config.yml`. It does not edit the
  config itself.
- `test-env/ensure` (`devops`) and `test-env/configure` (orchestrator) are
  the shared steps of the `test-env` phase (its manifest): `ensure` runs the
  proposed `tests` command and sets up the test runner and a smoke test when
  there is none, `configure` applies the commands with `ccpr config write`
  after the human's confirmation. They run before the items exist, so a
  project without a runnable test suite stops here.
- `create-items` (orchestrator) shows the backlog proposal to the human,
  creates the confirmed items under the epic and records the decision.
  Re-running it skips what exists.
- `retro/reflect` (orchestrator) is the shared step of the `retro`
  phase (its manifest), last on purpose: the reflection
  on this planning run, with the instincts written to the agents' memory or
  the orchestrator's rules and committed one by one, and the report
  `.ccpr-docs/retros/{run}-{phase}-{iteration}.md`. The report is per phase and iteration
  (`{run}-p4-planning-<iteration>`): an earlier phase's report never
  satisfies this gate.

## Judge: why `system-architekt`, and no `gate_by`

`system-architekt` knows the architecture and can tell whether the plan
covers it, in a sensible order. It is outside this team. The reviewer has
no shell, so the item listing and the commands are pasted into the
document. No phase-level `gate_by`: it would only label the `manual`
criterion with an agent judge, and that one belongs to the human.
