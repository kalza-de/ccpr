---
id: p1-concept
title: Concept
tags:
  - concept
team:
  - konzeptor
  - business-analyst
inputs:
  - .ccpr-docs/project/discovery.md
outputs:
  - .ccpr-docs/project/concept.md
steps:
  - features
  - business-case
  - scope
exit:
  - type: artifact
    path: .ccpr-docs/project/concept.md
    sections:
      - Features
      - User Journeys
      - Out of Scope
      - Business Case
      - Open Questions
      - Scope Decision
  - type: workitems
    check: milestone-exists
  - type: workitems
    check: epic-bound
  - type: review
    by: system-architekt
    check: >-
      the features are concrete and testable enough to design against (each
      has a description one could write a test for), the MVP cut is
      plausible (nothing essential missing, nothing obviously later work
      inside it), the user journeys cover the MVP features, Out of Scope is
      explicit, and the `## Scope Decision` section (milestones, epic,
      attached work items) matches the features listed, the epic and
      milestones named there exist according to the pasted `ccpr item show`
      and `ccpr milestone list` output, and the epic carries the MVP
      milestone
  - type: manual
    check: "The human confirmed the scope, the milestones and the contents of the epic as written in .ccpr-docs/project/concept.md"
---
# Concept phase

P1 of a software project: "what exactly are we building?" It produces one
document, `.ccpr-docs/project/concept.md` -- one per project, not per run -- and
ends by creating the project's milestones and its epic, and binding the
epic to the run.

## Input

`.ccpr-docs/project/discovery.md` from P0: problem, audience, goals, open
questions, and the starting point (including existing work items).

## Who does what

- `features` (`konzeptor`) turns the discovery into features with
  priorities, short user journeys and an explicit Out of Scope.
- `business-case` (`business-analyst`) adds one slim section instead of a
  full business model plus financial plan. For internal or non-commercial
  projects "not applicable" with a one-line reason is a valid answer.
- `scope` is an orchestrator step: only the orchestrator can talk to the
  human. It proposes milestones, gets the human's confirmation, then creates
  milestones and the epic and binds the epic to the run.

Neither agent invents answers; gaps go under Open Questions.

## Milestones and the epic

Milestones are project-wide versions such as "v1.0 MVP"; a target date is
optional and never blocks anything. `milestone-exists` is therefore a
project-level check: any milestone in the project satisfies it, not only
ones created in this run. The epic carries the MVP milestone and is bound
with `ccpr runs bind` (the recipe uses `work_item.mode: later`). A run that
was started with an epic already bound skips creating and binding;
`epic-bound` passes either way.

## Judge: why `system-architekt`, and no `gate_by`

The concept's next consumer is the architecture: can the features be
designed against? The `review` criterion names `system-architekt`, who is
outside this team, so it does not grade its own input. No phase-level
`gate_by`: it would only label the `manual` criterion with an agent judge,
and that one belongs to the human.
