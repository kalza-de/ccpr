---
id: software-project
version: 1
title: Software project
summary: From discovery to a finished epic -- discovery, concept, validation, design, planning, sprints and quality assurance.
work_item:
  mode: later
  types: [epic]
phases:
  - use: p0-discovery
    outcomes:
      go: continue
      no_go: "end:rejected"
  - use: p1-concept
  - use: p2-validation
    outcomes:
      proceed: continue
      stop: "end:rejected"
  - use: p3-architecture
  - use: p3-ux
  - use: p3-security
  - use: p4-planning
  - use: p5-sprint
    repeat: per-sprint
  - use: p6-qa
dod:
  - type: artifact
    path: .ccpr-docs/project/discovery.md
    check: ".ccpr-docs/project/discovery.md exists"
  - type: artifact
    path: .ccpr-docs/project/concept.md
    check: ".ccpr-docs/project/concept.md exists"
  - type: artifact
    path: .ccpr-docs/project/validation.md
    check: ".ccpr-docs/project/validation.md exists"
  - type: artifact
    path: .ccpr-docs/project/architecture.md
    check: ".ccpr-docs/project/architecture.md exists"
  - type: artifact
    path: .ccpr-docs/project/ux.md
    check: ".ccpr-docs/project/ux.md exists"
  - type: artifact
    path: .ccpr-docs/project/security.md
    check: ".ccpr-docs/project/security.md exists"
  - type: artifact
    path: .ccpr-docs/project/plan.md
    check: ".ccpr-docs/project/plan.md exists"
  - type: artifact
    path: .ccpr-docs/project/qa.md
    check: ".ccpr-docs/project/qa.md exists"
  - type: workitems
    check: epic-done
---
# Software project recipe

Takes a project from the first idea to a finished epic, one phase at a
time.

## Phases

1. **p0-discovery** -- is this worth doing? Interview, analysis of what
   already exists, and a go / no-go decision that only the human makes.
   The result is `.ccpr-docs/project/discovery.md`. See
   the manifest of the `p0-discovery` phase.
2. **p1-concept** -- what exactly are we building? Features with
   priorities, user journeys, out of scope, a slim business case, then
   milestones and the epic with the human's confirmation. The result is
   `.ccpr-docs/project/concept.md` plus the milestones and the bound epic. See
   the manifest of the `p1-concept` phase.
3. **p2-validation** -- do the assumptions hold? The risky assumptions are
   listed, technical ones are tested with throwaway spikes, the rest is
   backed by cited evidence, and the human decides to proceed or stop. The
   result is `.ccpr-docs/project/validation.md`. See
   the manifest of the `p2-validation` phase.
4. **p3-architecture** -- how do we build it? Stack, components, data
   model, interfaces, measurable requirements, key decisions, test
   strategy and infrastructure. The result is
   `.ccpr-docs/project/architecture.md`, plus `.ccpr-docs/project/stack.md` and, once the
   human confirmed them, stack rules in the agents' project memory (the
   shared `specialize` steps). See
   the manifest of the `p3-architecture` phase.
5. **p3-ux** -- how is it used? Optional by design: the phase asks whether
   there is a user interface; a project without one passes in minutes. The
   result is `.ccpr-docs/project/ux.md`. See the manifest of the `p3-ux` phase.
6. **p3-security** -- what can go wrong? Assets, threat model, and a control
   or an accepted risk for each threat; last so it covers the UI flows too.
   The result is `.ccpr-docs/project/security.md`. See
   the manifest of the `p3-security` phase.
7. **p4-planning** -- what do we build first? A backlog proposal covering
   features, UX flows and security controls, a buildable project (CI,
   linter) with proposed commands, a check that the tests can run (the
   shared steps of the `test-env` phase, its manifest) with the commands
   put into `ccpr.config.yml` with the human's confirmation, then the
   items under the epic, then a retro. The result is
   `.ccpr-docs/project/plan.md`. See
   the manifest of the `p4-planning` phase.
8. **p5-sprint** -- build the next slice. Repeats once per sprint (the
   human decides after each one whether to run another): plan the sprint
   from the backlog (with the dependencies between items), start it with the
   human (questions answered, items set `ready`), build the ready items
   one by one without a human present (test-first in a worktree per item,
   reviewed, judged by `qa-tester`, merged into the sprint's own branch
   in the sprint's own worktree, set `done`; a question goes into the ticket),
   close the sprint with the human, a retro, then a whole-sprint review. The
   main checkout stays on the branch the sprint started from; the human's decision after it
   merges the sprint branch into that branch and removes the sprint worktree. A
   run that started its sprint before the sprint moved into its own worktree finishes the
   old way, with the sprint branch checked out in the main checkout. The result is
   `.ccpr-docs/project/sprint.md`, overwritten by each sprint. See
   the manifest of the `p5-sprint` phase.
9. **p6-qa** -- is it stable enough to ship? Test cases for the features,
   the test strategy and every security control, automated and run; every
   failure becomes a bug under the epic, the human decides which bugs
   block the release, the blocking ones are fixed test-first and closed, then
   a retro and a whole-phase review. The result is `.ccpr-docs/project/qa.md`. See
   the manifest of the `p6-qa` phase.

## Definition of done

The discovery, concept, validation, architecture, ux, security, plan and
qa documents exist, and the run's epic has no open item: every story and
every release-blocking bug is done, anything else was moved out of the
epic on purpose. The sprint document is not listed: each sprint
overwrites it, and each sprint has its own gate.

## Work item

`work_item.mode: later`, type `epic`: the run starts without a work item.
The epic is created and bound to the run (`ccpr runs bind`) at the end of
P1, by the `scope` step. A follow-up run may start with an epic already
given; then P1 does not create or bind again.

## Rules

- **Go / no-go belongs to the human.** The orchestrator asks and records
  the answer with `ccpr outcome`; `no_go` (P0) and `stop` (P2) end the run
  as rejected.
- **Artifacts live under `.ccpr-docs/project/`**, one file per topic and per
  project. A follow-up run overwrites the file; git keeps the history.
- **Never invent answers.** Unknowns are written down as Open Questions.
