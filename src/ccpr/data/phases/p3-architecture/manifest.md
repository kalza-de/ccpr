---
id: p3-architecture
title: Architecture
tags:
  - design
  - architecture
team:
  - system-architekt
  - devops
inputs:
  - .ccpr-docs/project/discovery.md
  - .ccpr-docs/project/concept.md
  - .ccpr-docs/project/validation.md
outputs:
  - .ccpr-docs/project/architecture.md
  - .ccpr-docs/project/stack.md
steps:
  - architecture
  - infrastructure
  - specialize/ask
  - specialize/facts
  - specialize/apply
exit:
  - type: artifact
    path: .ccpr-docs/project/architecture.md
    sections:
      - Stack
      - Components
      - Data Model
      - Interfaces
      - Non-Functional Requirements
      - Decisions
      - Test Strategy
      - Infrastructure
      - Open Questions
  - type: review
    by: senior-developer
    check: >-
      the document is concrete enough to implement from: every component has
      a clear responsibility, the interfaces and the data model are specific
      enough to write code and tests against, each stack choice and key
      decision has a stated reason and consequence, the non-functional
      requirements are measurable, the test strategy is workable (levels,
      what runs in CI), and existing code from the Starting Point is extended
      rather than redesigned from scratch
  - type: manual
    check: "The human confirmed the architecture and the key decisions as written in .ccpr-docs/project/architecture.md"
  - type: artifact
    path: .ccpr-docs/project/stack.md
    sections:
      - Facts
      - Agent Rules
  - type: manual
    check: >-
      The human confirmed or declined each agent's stack rule draft in
      .ccpr-docs/project/stack.md, and every confirmed one is in
      .claude/agent-memory/<agent>/MEMORY.md, committed together with
      .ccpr-docs/project/stack.md
  - type: review
    by: senior-developer
    check: >-
      no baseline rule (B<n>) and no Must rule of
      .claude/rules/constitution.md is broken by a decision in
      .ccpr-docs/project/architecture.md (a project with no such file is checked
      against the baseline rules only); the review may list Must rules the architecture shows to be
      missing as a proposal for the human, and never writes them
---
# Architecture phase

P3 of a software project, part one: "how do we build it?" It produces one
document, `.ccpr-docs/project/architecture.md` -- one per project, not per run.
A follow-up run overwrites it; git keeps the history.

## Input

`.ccpr-docs/project/discovery.md` (including the Starting Point: existing code is
described and extended, not redesigned from scratch), `concept.md` and
`validation.md` from the earlier phases.

## Who does what

- `architecture` (`system-architekt`) writes the design: stack with
  reasons, components, data model, interfaces, measurable non-functional
  requirements, key decisions as short ADR-style entries (context /
  decision / consequence) and the test strategy.
- `infrastructure` (`devops`) adds hosting/runtime, CI/CD, environments,
  monitoring/logging and rough running costs. Self-hosted and simple by
  default; a managed service needs a reason.

Both steps write into the same document; each adds only its own section.

- `specialize/ask`, `specialize/facts` and `specialize/apply` are the shared
  steps of the `specialize` phase (its manifest), last on
  purpose: they read the finished `## Stack` and the key decisions.
  The orchestrator first shows the human the seven stack points prefilled
  from `architecture.md` and records the answers as the `## Stated` section
  of `.ccpr-docs/project/stack.md`. `system-architekt`
  writes `.ccpr-docs/project/stack.md` (the facts with their source paths and a
  draft of stack rules per agent), the orchestrator shows the drafts and,
  once the human confirmed them, writes them into the agents' project
  memory and commits it. `apply` first asks the human to confirm the stack, so
  no memory is written or committed on an unconfirmed one. After a failed gate that
  changes the stack, `specialize/ask`, `specialize/facts` and
  `specialize/apply` are repeated, `specialize/ask` prefilled from the changed
  `.ccpr-docs/project/architecture.md`. Their two exit
  criteria are last, so the ids of the earlier ones stay put.

## The constitution check

The project's constitution (`.claude/rules/constitution.md`, written by the
human) binds the design too: the last criterion has `senior-developer` check
that no baseline rule (`B<n>`) and no **Must** rule is broken by a decision in `architecture.md` (hosting,
data location, licences, security choices). Where the architecture shows a
rule to be missing (a decision the constitution should have an opinion on),
the judge lists it as a proposal for the human in its verdict; it never writes
the file, only the human decides what the constitution says. The judge has no
shell for this, so when briefing it the orchestrator must say explicitly "no
constitution file" or hand over the Must rules inline. The baseline rules
(`B<n>`) that ccpr ships bind the design too: the same criterion checks that no
decision in `architecture.md` breaks one, with or without a constitution file,
and they reach the judge in its start context. No constitution file: only the
baseline rules are checked (plain text in the `check`, criteria have no
conditional form). It is last so the ids of the others stay put.

## Judge: why `senior-developer`, and no `gate_by`

`senior-developer` has to build on this design, so it can tell whether the
document is concrete enough to implement. It is outside this team. The
reviewer has no shell, so everything it must check is written into the
document. No phase-level `gate_by`: it would only label the `manual`
criterion with an agent judge, and that one belongs to the human.
